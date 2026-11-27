"""会话列表与撤销（F01 API01）：本人全量清单 + 本人/授权管理员撤销。

契约（API-CONTRACT §API01）：GET /auth/sessions 身份 M——只本人、稳定排序
created_at,id，行只出 id/status/expires_at/last_seen_at 四键白名单、不回 token；
DELETE /auth/sessions/{session_id} 身份 M+CSRF——本人恒可、撤销他人需 members.update
种子码（计划裁决 4），目标行级限定本租户成员（不存在与越租户同形 404 防枚举），
单行 CAS 落空 → 401 SESSION_REVOKED（与 P2 logout 同口径）。守卫（Origin/CSRF）
失败零写入。全部虚构合成数据。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, text
from support_fixtures import m_login as _m_login

from app import db
from app.modules.identity import security as sec
from app.modules.identity.services import session_admin
from app.modules.identity.services.common import ServiceError

_ORIGIN = {"Origin": "http://testserver"}
_LIST_URL = "/api/v1/auth/sessions"
_ITEM_KEYS = {"id", "status", "expires_at", "last_seen_at"}
_PASSWORD = "correct-password-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _hex_id(column: str) -> str:
    # BINARY(16) 主键回读成 36 位连字符 uuid：跨表断言统一走 HEX 拼接
    return (
        f"LOWER(CONCAT_WS('-',SUBSTR(HEX({column}),1,8),SUBSTR(HEX({column}),9,4),"
        f"SUBSTR(HEX({column}),13,4),SUBSTR(HEX({column}),17,4),SUBSTR(HEX({column}),21)))"
    )


def _canonical_body(response) -> bytes:
    # trace_id 是每请求相关 id（契约信封字段，不含业务信息）：剥离后其余字节
    # 必须逐字节相等——防枚举两分支对调用方不可区分
    payload = response.json()
    payload.pop("trace_id", None)
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _session_id_by_token(db_engine, token: str) -> str:
    with db_engine.connect() as connection:
        session_id = connection.execute(
            text(
                f"SELECT {_hex_id('id')} FROM auth_sessions "
                "WHERE token_hash=:h"
            ),
            {"h": sec.token_hash(token)},
        ).scalar_one()
    return str(session_id)


def _session_row(db_engine, session_id: str) -> dict:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                f"SELECT {_hex_id('tenant_id')} AS tenant_id,"
                f" {_hex_id('membership_id')} AS membership_id,"
                f" {_hex_id('user_id')} AS user_id, {_hex_id('id')} AS id,"
                " status, token_hash, expires_at, last_seen_at, updated_at"
                " FROM auth_sessions WHERE id=UNHEX(REPLACE(:sid,'-',''))"
            ),
            {"sid": session_id},
        ).mappings().first()
    assert row is not None, session_id
    return dict(row)


def _seed_session_row(
    db_engine,
    *,
    tenant_id: str,
    membership_id: str,
    user_id: str,
    token: str,
    status: str = "active",
    created_at: datetime | None = None,
) -> str:
    """直插一条 M 会话行：终态/受控 created_at 的清单排序与终态断言用。"""
    session_id = str(uuid.uuid4())
    stamp = created_at or _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_sessions "
                "(tenant_id,id,created_at,updated_at,version,user_id,membership_id,token_hash,"
                " status,expires_at,last_seen_at,authz_version,access_mode,mfa_verified) "
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:sid,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),UNHEX(REPLACE(:member,'-','')),:hash,:status,"
                ":exp,:now,1,'normal',0)"
            ),
            {
                "tenant": tenant_id,
                "sid": session_id,
                "user": user_id,
                "member": membership_id,
                "hash": sec.token_hash(token),
                "status": status,
                "exp": stamp + timedelta(days=1),
                "now": stamp,
            },
        )
    return session_id


def _add_membership(
    db_engine, tenant_id: str, user_id: str, *, login_name: str
) -> str:
    member_id = str(uuid.uuid4())
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,"
                " status,authz_version) "
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:login_name,'active',1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "now": stamp,
            },
        )
    return member_id


def _as(client, token: str) -> None:
    client.cookies.clear()
    client.cookies.set("wa_session", token)


def _csrf(client) -> str:
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 200, response.text
    return response.json()["data"]["token"]


def _login_again(client, tenant, user) -> str:
    """同用户再次直登（第二个 M 会话）：覆盖 Cookie 后返回新 token。"""
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": user["email_normalized"],
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert response.status_code == 200, response.text
    token = client.cookies.get("wa_session")
    assert token, "登录后必须下发会话 Cookie"
    return token


def _delete(client, session_id: str, csrf: str, **headers):
    merged = {**_ORIGIN, "X-CSRF-Token": csrf, **headers}
    # 调用点写字面前缀：扫描器只认调用点字面量/可解析 f-string，
    # `f"{_LIST_URL}/..."` 认不到（见 scripts/check_negative_coverage_status.py）
    return client.delete(f"/api/v1/auth/sessions/{session_id}", headers=merged)


@pytest.fixture()
def query_counter(db_engine, migrated, clean_tables):
    # 服务层经 db.session() 的模块级引擎执行 SQL（与 db_engine 夹具不同实例），
    # 计数器必须挂在服务真正发查询的那个引擎上——test_switch_tenant 同款先例
    counter = {"n": 0, "statements": []}

    def _incr(_conn, _cursor, statement, *_a, **_k):
        counter["n"] += 1
        counter["statements"].append(statement)

    probe = db.session()
    try:
        service_engine = probe.get_bind()
    finally:
        probe.close()
    event.listen(service_engine, "before_cursor_execute", _incr)
    yield counter
    event.remove(service_engine, "before_cursor_execute", _incr)


# ---- 列表：四键白名单 + 不回 token + 本人全量含终态 + 稳定排序 + 租户圈定 ----


def test_list_sessions_whitelists_four_keys_covers_terminal_rows_and_own_scope(
    client, db_engine, make_tenant, make_user
):
    # 非管理员直登（codes=() 无 MFA）：m_login 返回 (tenant, csrf, member, user)
    tenant, _a_csrf, member_id, user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    token_1 = client.cookies.get("wa_session")
    assert token_1
    # 同用户第二会话（直登第二次覆盖 Cookie）
    token_2 = _login_again(client, tenant, user)
    assert token_2 != token_1
    sid_1 = _session_id_by_token(db_engine, token_1)
    sid_2 = _session_id_by_token(db_engine, token_2)

    # 同租户另一用户的会话（不得出现在本人列表）
    _b = _m_login(
        client, db_engine, make_tenant, make_user, None,
        tenant=tenant, login_name="bob", codes=(),
    )
    token_b = client.cookies.get("wa_session")
    sid_b = _session_id_by_token(db_engine, token_b)

    # 终态种子（受控 created_at）：R3 最早；R1/R2 同时刻并列（按 id 升序打破平局）
    base = _now() - timedelta(seconds=10)
    sid_r3 = _seed_session_row(
        db_engine, tenant_id=tenant["id"], membership_id=member_id,
        user_id=user["id"], token="terminal-r3-token-0123456789abcdef",
        status="revoked", created_at=base,
    )
    sid_r1 = _seed_session_row(
        db_engine, tenant_id=tenant["id"], membership_id=member_id,
        user_id=user["id"], token="terminal-r1-token-0123456789abcdef",
        status="revoked", created_at=base + timedelta(seconds=5),
    )
    sid_r2 = _seed_session_row(
        db_engine, tenant_id=tenant["id"], membership_id=member_id,
        user_id=user["id"], token="terminal-r2-token-0123456789abcdef",
        status="expired", created_at=base + timedelta(seconds=5),
    )

    # 同一用户在另一租户的会话（租户圈定：本人跨租户行不得出现在本租户列表）
    other_tenant = make_tenant()
    other_member = _add_membership(
        db_engine, other_tenant["id"], user["id"], login_name="cross-member"
    )
    sid_cross = _seed_session_row(
        db_engine, tenant_id=other_tenant["id"], membership_id=other_member,
        user_id=user["id"], token="cross-tenant-token-0123456789abcdef",
        created_at=base - timedelta(seconds=90),
    )

    _as(client, token_2)
    response = client.get(_LIST_URL)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"data", "page", "trace_id"}
    assert 1 <= payload["page"]["limit"] <= 100
    assert payload["page"]["next_cursor"] is None

    rows = payload["data"]
    # 3 条终态种子 + 两次登录 = 5 条（全量含终态）
    assert len(rows) == 5, rows
    # 键集精确（契约白名单）：只 id/status/expires_at/last_seen_at，无 tenant/user/token
    for row in rows:
        assert set(row) == _ITEM_KEYS, row
        assert row["status"] in {"active", "revoked", "expired"}
    # token 字符串与 token_hash 出网缺席（契约"不回 token"）
    body_text = response.text
    for secret in (token_1, token_2, token_b):
        assert secret not in body_text
    for secret in (
        "terminal-r1-token-0123456789abcdef",
        "terminal-r2-token-0123456789abcdef",
        "terminal-r3-token-0123456789abcdef",
        "cross-tenant-token-0123456789abcdef",
    ):
        assert sec.token_hash(secret) not in body_text
    assert "token_hash" not in body_text
    assert "_session_id" not in body_text

    ids = [row["id"] for row in rows]
    # 终态含入 + 稳定排序 created_at,id：R3 → (R1/R2 同刻按 id 平局) → 两次登录
    tie = sorted([sid_r1, sid_r2])
    assert ids == [sid_r3, *tie, sid_1, sid_2], ids
    assert {row["status"] for row in rows} == {"active", "revoked", "expired"}
    # 范围钉死：他人会话与本人跨租户会话都不出现
    assert sid_b not in ids
    assert sid_cross not in ids


# ---- 列表/撤销：无会话 401 ----


def test_sessions_endpoints_require_authentication(client):
    client.cookies.clear()
    assert client.get(_LIST_URL).status_code == 401
    missing = client.delete(f"{_LIST_URL}/{uuid.uuid4()}", headers=_ORIGIN)
    assert missing.status_code == 401, missing.text
    assert missing.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 撤销本人当前会话：204 + 落库 revoked + 该 Cookie 401 ----


def test_revoke_own_current_session_204_and_cookie_dies(
    client, db_engine, make_tenant, make_user
):
    tenant, csrf, member_id, user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    token = client.cookies.get("wa_session")
    sid = _session_id_by_token(db_engine, token)
    before = _session_row(db_engine, sid)

    response = _delete(client, sid, csrf)
    assert response.status_code == 204, response.text
    assert response.content == b""

    # happy path 落库精确断言：只有状态与更新时间推进，行身份与 token_hash 不动
    after = _session_row(db_engine, sid)
    assert after["status"] == "revoked"
    assert after["token_hash"] == before["token_hash"] == sec.token_hash(token)
    assert after["tenant_id"] == tenant["id"]
    assert after["membership_id"] == member_id
    assert after["user_id"] == user["id"]
    assert after["expires_at"] == before["expires_at"]

    # 该 Cookie 服务端已失效（不只是前端丢弃）
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 401, me.text
    assert me.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 撤销本人另一会话：无 members.update 照样 204（本人恒可）----


def test_revoke_own_other_session_allowed_without_admin_code(
    client, db_engine, make_tenant, make_user
):
    tenant, _seed_csrf, _member, user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    token_1 = client.cookies.get("wa_session")
    token_2 = _login_again(client, tenant, user)
    sid_1 = _session_id_by_token(db_engine, token_1)
    sid_2 = _session_id_by_token(db_engine, token_2)
    csrf = _csrf(client)

    response = _delete(client, sid_1, csrf)
    assert response.status_code == 204, response.text
    assert _session_row(db_engine, sid_1)["status"] == "revoked"
    # 当前会话不受影响；被撤的另一会话 Cookie 401
    assert _session_row(db_engine, sid_2)["status"] == "active"
    _as(client, token_1)
    assert client.get("/api/v1/auth/me").status_code == 401
    _as(client, token_2)
    assert client.get("/api/v1/auth/me").status_code == 200


# ---- 撤销他人：持 members.update → 204 + 落库 + 被撤 Cookie 401 ----


def test_revoke_other_member_session_with_members_update_204(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, admin_csrf, admin_member, admin_user = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        codes=("members.update",),
    )
    admin_token = client.cookies.get("wa_session")
    admin_sid = _session_id_by_token(db_engine, admin_token)

    _b = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        tenant=tenant, login_name="bob", codes=(),
    )
    b_token = client.cookies.get("wa_session")
    b_user_id = None
    with db_engine.connect() as connection:
        b_user_id = connection.execute(
            text(
                f"SELECT {_hex_id('user_id')} FROM auth_sessions "
                "WHERE token_hash=:h"
            ),
            {"h": sec.token_hash(b_token)},
        ).scalar_one()
    b_sid = _session_id_by_token(db_engine, b_token)
    b_before = _session_row(db_engine, b_sid)

    _as(client, admin_token)
    response = _delete(client, b_sid, admin_csrf)
    assert response.status_code == 204, response.text

    # happy path 落库精确断言：目标行只翻状态，行身份/哈希/到期不动；管理员会话不受影响
    b_after = _session_row(db_engine, b_sid)
    assert b_after["status"] == "revoked"
    assert b_after["token_hash"] == b_before["token_hash"] == sec.token_hash(b_token)
    assert b_after["user_id"] == b_user_id
    assert b_after["tenant_id"] == tenant["id"]
    assert b_after["expires_at"] == b_before["expires_at"]
    admin_after = _session_row(db_engine, admin_sid)
    assert admin_after["status"] == "active"
    assert admin_after["user_id"] == admin_user["id"]
    assert admin_after["membership_id"] == admin_member

    # 被撤成员 Cookie 401；管理员仍 200
    _as(client, b_token)
    assert client.get("/api/v1/auth/me").status_code == 401
    _as(client, admin_token)
    assert client.get("/api/v1/auth/me").status_code == 200


# ---- 撤销他人：无 members.update → 403 零写入 ----


def test_revoke_other_member_session_without_admin_code_403_zero_write(
    client, db_engine, make_tenant, make_user
):
    tenant, a_csrf, _a_member, _a_user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    a_token = client.cookies.get("wa_session")
    _b = _m_login(
        client, db_engine, make_tenant, make_user, None,
        tenant=tenant, login_name="bob", codes=(),
    )
    b_token = client.cookies.get("wa_session")
    b_sid = _session_id_by_token(db_engine, b_token)
    b_before = _session_row(db_engine, b_sid)

    _as(client, a_token)
    response = _delete(client, b_sid, a_csrf)
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert error["message"] == "权限不足"

    # 零写入：目标行逐列不动（含 updated_at/last_seen_at），操作者会话仍有效
    assert _session_row(db_engine, b_sid) == b_before
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text


# ---- 防枚举：不存在目标与越租户目标同形 404 + 查询数等量 ----


def test_revoke_unknown_and_cross_tenant_targets_share_identical_404(
    client, query_counter, db_engine, make_tenant, make_user
):
    tenant, a_csrf, _member, _user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    a_token = client.cookies.get("wa_session")

    # 越租户真实目标：另一租户成员的 active 会话
    _other = _m_login(
        client, db_engine, make_tenant, make_user, None, login_name="carol", codes=()
    )
    cross_token = client.cookies.get("wa_session")
    cross_sid = _session_id_by_token(db_engine, cross_token)
    cross_before = _session_row(db_engine, cross_sid)
    _as(client, a_token)

    unknown_sid = str(uuid.uuid4())
    query_counter["n"] = 0
    query_counter["statements"].clear()
    unknown = _delete(client, unknown_sid, a_csrf)
    assert unknown.status_code == 404, unknown.text
    count_unknown = query_counter["n"]

    query_counter["n"] = 0
    query_counter["statements"].clear()
    cross = _delete(client, cross_sid, a_csrf)
    assert cross.status_code == 404, cross.text
    count_cross = query_counter["n"]

    # 同码同文同形（剥 trace_id 逐字节相等）：调用方无法区分不存在与越租户
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert cross.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert _canonical_body(unknown) == _canonical_body(cross)
    # 语句数等量：同一 404 分支，缺失路径与命中路径（越租户行存在但不属本租户）
    assert count_unknown == count_cross, (
        count_unknown,
        count_cross,
        query_counter["statements"],
    )
    # 越租户目标零写入
    assert _session_row(db_engine, cross_sid) == cross_before


# ---- 重复撤销 → 401 SESSION_REVOKED（与 P2 logout 同口径）----


def test_revoke_twice_returns_session_revoked_401(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, admin_csrf, _admin_member, _admin_user = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        codes=("members.update",),
    )
    admin_token = client.cookies.get("wa_session")
    _b = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        tenant=tenant, login_name="bob", codes=(),
    )
    b_token = client.cookies.get("wa_session")
    b_sid = _session_id_by_token(db_engine, b_token)
    _as(client, admin_token)

    first = _delete(client, b_sid, admin_csrf)
    assert first.status_code == 204, first.text
    second = _delete(client, b_sid, admin_csrf)
    assert second.status_code == 401, second.text
    assert second.json()["error"]["code"] == "SESSION_REVOKED"
    assert second.json()["error"]["message"] == "会话已失效"
    assert _session_row(db_engine, b_sid)["status"] == "revoked"
    # 操作者会话不受重复撤销影响
    assert _session_row(db_engine, _session_id_by_token(db_engine, admin_token))[
        "status"
    ] == "active"


# ---- 守卫：Origin/CSRF 403 零写入；路径参数非法 422 ----


def test_revoke_enforces_origin_and_csrf_without_writes(
    client, db_engine, make_tenant, make_user
):
    tenant, a_csrf, _a_member, _a_user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    a_token = client.cookies.get("wa_session")
    _b = _m_login(
        client, db_engine, make_tenant, make_user, None,
        tenant=tenant, login_name="bob", codes=(),
    )
    b_token = client.cookies.get("wa_session")
    b_sid = _session_id_by_token(db_engine, b_token)
    b_before = _session_row(db_engine, b_sid)
    _as(client, a_token)
    a_sid = _session_id_by_token(db_engine, a_token)

    missing_origin = client.delete(
        f"{_LIST_URL}/{b_sid}", headers={"X-CSRF-Token": a_csrf}
    )
    assert missing_origin.status_code == 403, missing_origin.text
    assert missing_origin.json()["error"]["message"] == "Origin 校验失败"

    cross_origin = client.delete(
        f"{_LIST_URL}/{b_sid}",
        headers={"Origin": "https://evil.example", "X-CSRF-Token": a_csrf},
    )
    assert cross_origin.status_code == 403, cross_origin.text
    assert cross_origin.json()["error"]["code"] == "FORBIDDEN"

    missing_csrf = client.delete(f"{_LIST_URL}/{b_sid}", headers=_ORIGIN)
    assert missing_csrf.status_code == 403, missing_csrf.text
    assert missing_csrf.json()["error"]["message"] == "CSRF 校验失败"

    wrong_csrf = client.delete(
        f"{_LIST_URL}/{b_sid}", headers={**_ORIGIN, "X-CSRF-Token": "0" * 32}
    )
    assert wrong_csrf.status_code == 403, wrong_csrf.text
    assert wrong_csrf.json()["error"]["message"] == "CSRF 校验失败"

    # 四类拒绝全部先于服务层：目标行与操作者行零写入
    assert _session_row(db_engine, b_sid) == b_before
    assert _session_row(db_engine, a_sid)["status"] == "active"
    assert client.get("/api/v1/auth/me").status_code == 200

    # 路径参数非 uuid → 422 VALIDATION_FAILED（契约 format:uuid）
    malformed = client.delete(
        f"{_LIST_URL}/not-a-uuid", headers={**_ORIGIN, "X-CSRF-Token": a_csrf}
    )
    assert malformed.status_code == 422, malformed.text
    assert malformed.json()["error"]["code"] == "VALIDATION_FAILED"


# ---- 服务层直调：当前会话缺失（并发终态回退 401，读侧口径同源）----


def test_list_sessions_service_rejects_unknown_current_session():
    with pytest.raises(ServiceError) as excinfo:
        session_admin.list_sessions(str(uuid.uuid4()))
    error = excinfo.value
    assert (error.code, error.status_code) == ("AUTH_REQUIRED", 401)


def test_revoke_session_service_rejects_unknown_current_session():
    with pytest.raises(ServiceError) as excinfo:
        session_admin.revoke_session(
            str(uuid.uuid4()), str(uuid.uuid4()), require_permission=lambda _code: None
        )
    error = excinfo.value
    assert (error.code, error.status_code) == ("AUTH_REQUIRED", 401)
