"""MFA step-up（F01 API01，DEC11 ②）：切换进管理员上下文的二次验证。

契约（API-CONTRACT §API01）与本计划裁决 1-5：
- 列规格：auth_sessions.mfa_verified 非空、无 DB 默认值——服务层显式赋值，
  INSERT 必须显式带 0/1 回读（P3 教训：隐式默认会掩盖赋值缺失）；
- 登录赋值：管理员 MFA 登录签发即 1（P1 必 MFA）、非管理员直登 0；
- POST /auth/mfa/step-up M+CSRF {code:V(6..8)} → 204：验 TOTP 后单行 CAS 置 1，
  **只作用于当前会话行**，不跨会话/跨租户传播（P5 HIGH-1 教训）；
  失败计数 scope="mfa_stepup" 5 次/15 分钟 → 429 RATE_LIMITED + Retry-After；
  无 MFA 绑定 → 403 固定文案指路绑定（不绕道 enrollment）；
  会话已撤销 → 401 SESSION_REVOKED（P2 logout 同口径）；
- switch-tenant 闸：目标有效权限 ∩ security.ADMIN_PERMISSIONS 非空且当前会话
  mfa_verified=0 → 403 单一固定文案指路 step-up；非管理员目标不看该标记；
  restricted 降级路径同适用。
全部虚构合成数据。
双门 RED 判据（Origin/CSRF）：本文件的 403 断言绑 `message` 文案，不只断状态码——
只断 403 时摘掉任一道门都还是 403，分不清失效的是哪一道。守卫用例里跨站负向请求带
**合法** `X-CSRF-Token`：摘掉 Origin 门后请求才能走到 2xx，RED 落点是「门没了」而不是
「撞上下一道门」。RED 分两次单摘、各自还原并核产品文件 hash：① 只摘 Origin 门
（`check_csrf` 里 `same_origin` 的 raise）；② 只摘 token 校验那一行，不碰 Origin 段。
文案「Origin 校验失败」/「CSRF 校验失败」是用户可见契约，改文案时同步改这里。
`check_csrf` 的缺头分支（`:236` 的提前返回）不能用摘门法验证：摘掉后 `provided=None`
会传进 `hmac.compare_digest(None, expected)` 变成 500 崩溃——「缺 token → 403」正是靠
那段提前返回才成立，重构时把它当冗余删掉，入口就会 500。所以 CSRF 门的 RED 用「同源 +
存在但错误的 token」摘 `:238` 比对分支（→ 204/200）。摘门类 RED 先自问一句：摘掉这行
之后，请求是走到 2xx，还是 500 / 下一道门？只有前者能当 RED。`switch-tenant` 同受此约束。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import inspect, text
from support_fixtures import m_login as _m_login
from totp_helpers import INVALID_TOTP, _totp_now

from app.modules.identity import security as sec
from app.modules.identity.services import sessions as session_svc
from app.modules.identity.services.common import ServiceError

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "step-up-pass-123"
_STEP_UP_URL = "/api/v1/auth/mfa/step-up"
_SWITCH_URL = "/api/v1/auth/switch-tenant"
_ADMIN_CODE = "members.update"  # ∈ security.ADMIN_PERMISSIONS：管理员语义单源
_STEP_UP_SCOPE = "mfa_stepup"
# 闸固定文案必须含 step-up 指路（裁决 5：管理员目标未验证只有一种 403 文案）
_GATE_MSG_HINT = "step-up"
_BINDING_MSG_HINT = "绑定"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _hex_id(column: str) -> str:
    # BINARY(16) 主键回读成 36 位连字符 uuid：跨表断言统一走 HEX 拼接
    return (
        f"LOWER(CONCAT_WS('-',SUBSTR(HEX({column}),1,8),SUBSTR(HEX({column}),9,4),"
        f"SUBSTR(HEX({column}),13,4),SUBSTR(HEX({column}),17,4),SUBSTR(HEX({column}),21)))"
    )


def _csrf(client) -> str:
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 200, response.text
    return response.json()["data"]["token"]


def _step_up(client, code: str, csrf: str | None = None):
    headers = dict(_ORIGIN)
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(_STEP_UP_URL, json={"code": code}, headers=headers)


def _switch(client, tenant_code: str, csrf: str | None = None):
    headers = dict(_ORIGIN)
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(_SWITCH_URL, json={"tenant_code": tenant_code}, headers=headers)


def _session_row_by_token(db_engine, token: str) -> dict:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                f"SELECT {_hex_id('id')} AS id, mfa_verified, status FROM auth_sessions "
                "WHERE token_hash=:h"
            ),
            {"h": sec.token_hash(token)},
        ).mappings().one()
    return dict(row)


def _session_ids(db_engine, user_id: str) -> list[dict]:
    with db_engine.connect() as connection:
        rows = connection.execute(
            text(
                f"SELECT {_hex_id('id')} AS id, mfa_verified, status FROM auth_sessions "
                "WHERE user_id=UNHEX(REPLACE(:u,'-',''))"
            ),
            {"u": user_id},
        ).mappings()
        return [dict(row) for row in rows]


def _add_membership(
    db_engine, tenant_id: str, user_id: str, *, login_name: str, now: datetime
) -> str:
    member_id = str(uuid.uuid4())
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
                "now": now,
            },
        )
    return member_id


def _grant_codes(
    db_engine, tenant_id: str, member_id: str, codes: tuple[str, ...], now: datetime
) -> None:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,"
                " :name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": f"role-{member_id[:8]}"},
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions"
                " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                " UNHEX(REPLACE(:r,'-','')), :code)"
            ),
            [
                {"t": tenant_id, "id": str(uuid.uuid4()), "now": now, "r": role_id, "code": code}
                for code in codes
            ],
        )
        connection.execute(
            text(
                "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                " membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),:now,:now,1,"
                " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": tenant_id, "i": str(uuid.uuid4()), "now": now, "m": member_id, "r": role_id},
        )


def _seed_bound_user(make_user, mfa_keyring) -> tuple[dict, str]:
    """已绑定 MFA 的用户（TOTP 密钥与其 mfa_secret_ref 对应）——step-up 用例主体。"""
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(_PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
    )
    return user, secret


def _login_source(
    client, db_engine, make_tenant, make_user, mfa_keyring, *, user=None, secret=None
) -> tuple[dict, dict, str]:
    """非管理员直登（免 MFA）取得 mfa_verified=0 的源会话；返回 (tenant, user, secret)。"""
    if user is None:
        user, secret = _seed_bound_user(make_user, mfa_keyring)
    tenant, _csrf_token, _member_id, user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(),
        user=user,
        secret=secret,
        password=_PASSWORD,
    )
    token = client.cookies.get("wa_session")
    assert token, "直登必须下发会话 Cookie"
    return tenant, user, secret, token


def _canonical_body(response) -> bytes:
    payload = response.json()
    payload.pop("trace_id", None)
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _insert_session_row(
    db_engine, *, tenant_id: str, membership_id: str, user_id: str, mfa_verified: int
) -> str:
    session_id = str(uuid.uuid4())
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_sessions "
                "(tenant_id,id,created_at,updated_at,version,user_id,membership_id,token_hash,"
                " status,expires_at,last_seen_at,authz_version,access_mode,mfa_verified) "
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:sid,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),UNHEX(REPLACE(:member,'-','')),:hash,'active',"
                ":exp,:now,1,'normal',:mfa)"
            ),
            {
                "tenant": tenant_id,
                "sid": session_id,
                "user": user_id,
                "member": membership_id,
                "hash": sec.token_hash(f"smoke-token-{session_id}"),
                "exp": stamp + timedelta(days=1),
                "now": stamp,
                "mfa": mfa_verified,
            },
        )
    return session_id


# ---- 列规格：非空 + 无 DB 默认 + INSERT 显式 0/1 回读 ----


def test_auth_sessions_mfa_verified_column_is_not_null_without_db_default(
    db_engine, migrated, make_tenant, make_membership
):
    columns = {
        column["name"]: column
        for column in inspect(db_engine).get_columns("auth_sessions")
    }
    assert "mfa_verified" in columns, columns.keys()
    assert columns["mfa_verified"]["nullable"] is False
    # 无 DB 默认值：赋值只能来自服务层显式传参，隐式默认会掩盖赋值缺失
    assert columns["mfa_verified"].get("default") is None

    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status="active")
    zero_id = _insert_session_row(
        db_engine,
        tenant_id=tenant["id"],
        membership_id=member["id"],
        user_id=member["user_id"],
        mfa_verified=0,
    )
    one_id = _insert_session_row(
        db_engine,
        tenant_id=tenant["id"],
        membership_id=member["id"],
        user_id=member["user_id"],
        mfa_verified=1,
    )
    with db_engine.connect() as connection:
        flags = {
            str(row[0]): int(row[1])
            for row in connection.execute(
                text(
                    f"SELECT {_hex_id('id')} AS id, mfa_verified FROM auth_sessions "
                    "WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                ),
                {"t": tenant["id"]},
            )
        }
    assert flags[zero_id] == 0, flags
    assert flags[one_id] == 1, flags


# ---- 登录赋值：管理员 MFA 登录 → 1；非管理员直登 → 0 ----


def test_admin_mfa_login_issues_session_with_mfa_verified(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, _csrf_token, _member_id, _user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(_ADMIN_CODE,),
        password=_PASSWORD,
    )
    row = _session_row_by_token(db_engine, client.cookies.get("wa_session"))
    assert row["status"] == "active"
    assert int(row["mfa_verified"]) == 1, row


def test_non_admin_direct_login_issues_session_without_mfa_verified(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, _user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    row = _session_row_by_token(db_engine, token)
    assert row["status"] == "active"
    assert int(row["mfa_verified"]) == 0, row


# ---- step-up：正确 TOTP → 204 + 落库 1；随后切管理员目标继承标记 ----


def test_step_up_sets_flag_then_admin_switch_succeeds_and_inherits_flag(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _source, user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    target = make_tenant()
    target_member = _add_membership(
        db_engine, target["id"], user["id"], login_name="stepup-target",
        now=user["created_at"],
    )
    _grant_codes(db_engine, target["id"], target_member, (_ADMIN_CODE,), user["created_at"])

    # 未验证会话切管理员目标 → 403 固定文案 + 指路 step-up，且零切换写入
    blocked = _switch(client, target["code"], _csrf(client))
    assert blocked.status_code == 403, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert _GATE_MSG_HINT in error["message"], error["message"]
    rows = _session_ids(db_engine, user["id"])
    assert len(rows) == 1 and rows[0]["status"] == "active", rows
    assert int(rows[0]["mfa_verified"]) == 0, rows

    identity_hash = sec.token_hash(f"{_STEP_UP_SCOPE}|{user['id']}")
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_failure_counters "
                "(scope,identity_hash,failures,locked_until,updated_at) "
                "VALUES (:scope,:hash,4,NULL,:now)"
            ),
            {"scope": _STEP_UP_SCOPE, "hash": identity_hash, "now": _now()},
        )
    # step-up 成功 → 204；当前会话置位和共享失败预算清零均须提交。
    stepped = _step_up(client, _totp_now(secret), _csrf(client))
    assert stepped.status_code == 204, stepped.text
    assert stepped.content == b""
    row = _session_row_by_token(db_engine, token)
    assert int(row["mfa_verified"]) == 1, row
    assert row["status"] == "active"
    with db_engine.connect() as connection:
        failures = connection.execute(
            text(
                "SELECT failures FROM auth_failure_counters "
                "WHERE scope=:scope AND identity_hash=:hash"
            ),
            {"scope": _STEP_UP_SCOPE, "hash": identity_hash},
        ).scalar_one()
    assert failures == 0

    # 同会话再切管理员目标 → 200，新会话继承 mfa_verified=1（switch 继承口径）
    switched = _switch(client, target["code"], _csrf(client))
    assert switched.status_code == 200, switched.text
    new_token = client.cookies.get("wa_session")
    assert new_token and new_token != token
    new_row = _session_row_by_token(db_engine, new_token)
    assert new_row["status"] == "active"
    assert new_row["id"] != row["id"]
    assert int(new_row["mfa_verified"]) == 1, new_row
    old_row = _session_row_by_token(db_engine, token)
    assert old_row["status"] == "revoked"
    assert int(old_row["mfa_verified"]) == 1, old_row


# ---- switch 闸：非管理员目标不看标记 ----


def test_switch_to_non_admin_target_ignores_mfa_flag(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _source, user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0
    target = make_tenant()
    _add_membership(
        db_engine, target["id"], user["id"], login_name="plain-target",
        now=user["created_at"],
    )  # 无任何权限码 → 非管理员目标

    switched = _switch(client, target["code"], _csrf(client))
    assert switched.status_code == 200, switched.text
    new_row = _session_row_by_token(db_engine, client.cookies.get("wa_session"))
    assert new_row["status"] == "active"
    assert int(new_row["mfa_verified"]) == 0, new_row


# ---- switch 闸：管理员直登会话（P1 必 MFA）免 step-up ----


def test_admin_login_session_switches_to_admin_target_without_step_up(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, _csrf_token, _member_id, user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(_ADMIN_CODE,),
        password=_PASSWORD,
    )
    token = client.cookies.get("wa_session")
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 1

    target = make_tenant()
    target_member = _add_membership(
        db_engine, target["id"], user["id"], login_name="admin-target",
        now=user["created_at"],
    )
    _grant_codes(db_engine, target["id"], target_member, (_ADMIN_CODE,), user["created_at"])

    switched = _switch(client, target["code"], _csrf(client))
    assert switched.status_code == 200, switched.text
    new_row = _session_row_by_token(db_engine, client.cookies.get("wa_session"))
    assert int(new_row["mfa_verified"]) == 1, new_row


# ---- switch 闸：normal 与 restricted（降级）两路径同一条固定文案 ----


def test_admin_gate_uses_single_fixed_message_across_target_modes(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _source, user, _secret, _token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )

    def _admin_target(status: str) -> dict:
        target = make_tenant(status=status)
        member_id = _add_membership(
            db_engine,
            target["id"],
            user["id"],
            login_name=f"gate-{status}",
            now=user["created_at"],
        )
        _grant_codes(db_engine, target["id"], member_id, (_ADMIN_CODE,), user["created_at"])
        return target

    normal_target = _admin_target("active")
    restricted_target = _admin_target("suspended")

    normal = _switch(client, normal_target["code"], _csrf(client))
    restricted = _switch(client, restricted_target["code"], _csrf(client))
    assert normal.status_code == restricted.status_code == 403, (normal.text, restricted.text)
    assert normal.json()["error"]["code"] == "FORBIDDEN"
    assert _GATE_MSG_HINT in normal.json()["error"]["message"]
    # 裁决 5：两种管理员目标拒绝对调用方逐字节同形（剥 trace_id），不细分拒绝面细节
    assert _canonical_body(normal) == _canonical_body(restricted)
    rows = _session_ids(db_engine, user["id"])
    assert len(rows) == 1 and rows[0]["status"] == "active", rows


# ---- step-up 失败：401 + 节流计数 ----


def test_step_up_wrong_code_returns_401_and_counts_failure(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    wrong = _step_up(client, INVALID_TOTP, _csrf(client))
    assert wrong.status_code == 401, wrong.text
    assert wrong.json()["error"]["code"] == "MFA_CODE_INVALID"
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0

    with db_engine.connect() as connection:
        failures = connection.execute(
            text(
                "SELECT failures, locked_until FROM auth_failure_counters "
                "WHERE scope=:scope AND identity_hash=:h"
            ),
            {"scope": _STEP_UP_SCOPE, "h": sec.token_hash(f"{_STEP_UP_SCOPE}|{user['id']}")},
        ).mappings().one()
    assert int(failures["failures"]) == 1, dict(failures)
    assert failures["locked_until"] is None, dict(failures)


# ---- step-up 节流：5 次后 429 + Retry-After ----


def test_step_up_throttles_after_five_failures(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, _user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    for attempt in range(5):
        rejected = _step_up(client, INVALID_TOTP, _csrf(client))
        assert rejected.status_code == 401, (attempt, rejected.text)
        assert rejected.json()["error"]["code"] == "MFA_CODE_INVALID"

    locked = _step_up(client, INVALID_TOTP, _csrf(client))
    assert locked.status_code == 429, locked.text
    assert locked.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(locked.headers["Retry-After"]) <= 900, locked.headers
    # 锁定不改会话状态：mfa_verified 仍 0，会话仍 active
    row = _session_row_by_token(db_engine, token)
    assert int(row["mfa_verified"]) == 0 and row["status"] == "active", row


# ---- step-up：无 MFA 绑定 → 403 固定文案指路绑定 ----


def test_step_up_without_mfa_binding_returns_403_with_binding_guidance(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, _csrf_token, _member_id, user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(),
        password=_PASSWORD,
    )
    assert user["mfa_secret_ref"] is None, user
    token = client.cookies.get("wa_session")
    rejected = _step_up(client, _totp_now("JBSWY3DPEHPK3PXP"), _csrf(client))
    assert rejected.status_code == 403, rejected.text
    error = rejected.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert _BINDING_MSG_HINT in error["message"], error["message"]
    row = _session_row_by_token(db_engine, token)
    assert int(row["mfa_verified"]) == 0, row
    # 无绑定路径不绕 enrollment、也不消耗 step-up 节流计数
    with db_engine.connect() as connection:
        counted = connection.execute(
            text(
                "SELECT COUNT(*) FROM auth_failure_counters WHERE scope=:scope"
            ),
            {"scope": _STEP_UP_SCOPE},
        ).scalar_one()
    assert int(counted) == 0, counted
    assert tenant["code"]


# ---- step-up 守卫：Origin/CSRF 拒绝零写入 ----


def test_step_up_requires_origin_and_csrf_without_writes(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    code = _totp_now(secret)
    csrf = _csrf(client)

    cross_origin = client.post(
        "/api/v1/auth/mfa/step-up",
        json={"code": code},
        headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf},
    )
    assert cross_origin.status_code == 403, cross_origin.text
    assert cross_origin.json()["error"]["code"] == "FORBIDDEN"
    # 跨站负向带的是**合法** X-CSRF-Token：文案必须是 Origin 门那一句，
    # 否则摘掉 Origin 门的 RED 会落到 CSRF 门上，分不清是哪道门失效
    assert cross_origin.json()["error"]["message"] == "Origin 校验失败"

    missing_origin = client.post("/api/v1/auth/mfa/step-up", json={"code": code})
    assert missing_origin.status_code == 403, missing_origin.text
    assert missing_origin.json()["error"]["message"] == "Origin 校验失败"

    missing_csrf = client.post(
        "/api/v1/auth/mfa/step-up", json={"code": code}, headers=_ORIGIN
    )
    assert missing_csrf.status_code == 403, missing_csrf.text
    assert missing_csrf.json()["error"]["message"] == "CSRF 校验失败"

    wrong_csrf = client.post(
        "/api/v1/auth/mfa/step-up",
        json={"code": code},
        headers={**_ORIGIN, "X-CSRF-Token": "0" * 32},
    )
    assert wrong_csrf.status_code == 403, wrong_csrf.text
    assert wrong_csrf.json()["error"]["message"] == "CSRF 校验失败"

    # 四类守卫全拒在服务层之前：标志未动、未记节流计数
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0
    with db_engine.connect() as connection:
        counted = connection.execute(
            text("SELECT COUNT(*) FROM auth_failure_counters WHERE scope=:scope"),
            {"scope": _STEP_UP_SCOPE},
        ).scalar_one()
    assert int(counted) == 0, counted
    assert _session_ids(db_engine, user["id"])


# ---- step-up DTO：extra=forbid、V(6..8) ----


def test_step_up_validates_dto_without_writes(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, _user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    csrf = _csrf(client)
    headers = {**_ORIGIN, "X-CSRF-Token": csrf}

    too_short = client.post(_STEP_UP_URL, json={"code": "12345"}, headers=headers)
    assert too_short.status_code == 422, too_short.text
    assert too_short.json()["error"]["code"] == "VALIDATION_FAILED"

    too_long = client.post(_STEP_UP_URL, json={"code": "1" * 9}, headers=headers)
    assert too_long.status_code == 422, too_long.text

    missing = client.post(_STEP_UP_URL, json={}, headers=headers)
    assert missing.status_code == 422, missing.text

    extra = client.post(
        _STEP_UP_URL,
        json={"code": _totp_now(secret), "tenant_code": "x"},
        headers=headers,
    )
    assert extra.status_code == 422, extra.text
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0


# ---- 并发 CAS：会话已撤销后 step-up → 401 SESSION_REVOKED（P2 logout 同口径）----


def test_step_up_service_on_revoked_session_returns_session_revoked(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    row = _session_row_by_token(db_engine, token)
    csrf = _csrf(client)  # 先取 CSRF：撤销后 /auth/csrf 自己也会 401
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth_sessions SET status='revoked' "
                "WHERE tenant_id IS NOT NULL AND id=UNHEX(REPLACE(:sid,'-',''))"
            ),
            {"sid": row["id"]},
        )

    with pytest.raises(ServiceError) as excinfo:
        session_svc.step_up_mfa(row["id"], _totp_now(secret))
    error = excinfo.value
    assert (error.code, error.status_code) == ("SESSION_REVOKED", 401)

    # API 层分型：认证层先拒（Cookie 会话已死）→ AUTH_REQUIRED，与服务层分型并存
    rejected = _step_up(client, _totp_now(secret), csrf)
    assert rejected.status_code == 401, rejected.text
    assert rejected.json()["error"]["code"] == "AUTH_REQUIRED"
    with db_engine.connect() as connection:
        flag = connection.execute(
            text(
                "SELECT mfa_verified FROM auth_sessions "
                "WHERE tenant_id IS NOT NULL AND id=UNHEX(REPLACE(:sid,'-',''))"
            ),
            {"sid": row["id"]},
        ).scalar_one()
    assert int(flag) == 0, flag


# ---- step-up 作用域：只升当前会话行，不跨会话传播（P5 HIGH-1 教训）----


def test_step_up_only_affects_the_current_session_row(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _source, user, secret, _token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    # 同用户第二个直登会话（Cookie 被覆盖成第二会话）
    again = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": _source["code"],
            "username": user["email_normalized"],
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert again.status_code == 200, again.text
    current_id = _session_row_by_token(db_engine, client.cookies.get("wa_session"))["id"]
    rows = _session_ids(db_engine, user["id"])
    assert len(rows) == 2, rows
    other_ids = [row["id"] for row in rows if row["id"] != current_id]
    assert len(other_ids) == 1, rows

    stepped = _step_up(client, _totp_now(secret), _csrf(client))
    assert stepped.status_code == 204, stepped.text

    flags = {row["id"]: int(row["mfa_verified"]) for row in _session_ids(db_engine, user["id"])}
    assert flags[current_id] == 1, flags  # 当前（Cookie 指向）会话已升
    assert flags[other_ids[0]] == 0, flags  # 另一会话不被波及


# ---- step-up 错误分支：账号停用 / MFA 凭据解不开 → 各自分型 ----


def test_step_up_disabled_user_returns_401(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    row = _session_row_by_token(db_engine, token)
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET disabled=1 WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        )

    # 会话行仍 active，但账号已停用：服务层拒验（401，与读侧 AUTH_REQUIRED 同口径）
    with pytest.raises(ServiceError) as excinfo:
        session_svc.step_up_mfa(row["id"], _totp_now(secret))
    error = excinfo.value
    assert (error.code, error.status_code) == ("AUTH_REQUIRED", 401)
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0


def test_step_up_unusable_secret_envelope_returns_503(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _tenant, user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    row = _session_row_by_token(db_engine, token)
    # 形态合法但 key id 不在密钥环里：解密不可用 → 503（不回落成"验证码错误"）
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE users SET mfa_secret_ref='enc:v1:ghostkey:AAAA:BBBB' "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": user["id"]},
        )

    with pytest.raises(ServiceError) as excinfo:
        session_svc.step_up_mfa(row["id"], "123456")
    error = excinfo.value
    assert (error.code, error.status_code) == ("SERVICE_UNAVAILABLE", 503)
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0


def test_step_up_cas_miss_after_concurrent_revoke_returns_session_revoked(
    client, db_engine, make_tenant, make_user, mfa_keyring, monkeypatch
):
    _tenant, user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    row = _session_row_by_token(db_engine, token)
    identity_hash = sec.token_hash(f"{_STEP_UP_SCOPE}|{user['id']}")
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_failure_counters "
                "(scope,identity_hash,failures,locked_until,updated_at) "
                "VALUES (:scope,:hash,4,NULL,:now)"
            ),
            {"scope": _STEP_UP_SCOPE, "hash": identity_hash, "now": _now()},
        )

    # 并发撤销发生在"验码通过"与"置位 UPDATE"之间：CAS 按 status='active' 落空，
    # 必须整体回滚不落半套状态（401 分型同 P2 logout）
    def _verify_then_revoke(_secret, _code):
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE auth_sessions SET status='revoked' "
                    "WHERE tenant_id IS NOT NULL AND id=UNHEX(REPLACE(:sid,'-',''))"
                ),
                {"sid": row["id"]},
            )
        return True

    monkeypatch.setattr(sec, "totp_verify", _verify_then_revoke)
    with pytest.raises(ServiceError) as excinfo:
        session_svc.step_up_mfa(row["id"], "123456")
    error = excinfo.value
    assert (error.code, error.status_code) == ("SESSION_REVOKED", 401)

    with db_engine.connect() as connection:
        state = connection.execute(
            text(
                f"SELECT status, {_hex_id('id')} AS id, mfa_verified FROM auth_sessions "
                "WHERE tenant_id IS NOT NULL AND id=UNHEX(REPLACE(:sid,'-',''))"
            ),
            {"sid": row["id"]},
        ).mappings().one()
    assert dict(state)["status"] == "revoked"
    assert int(dict(state)["mfa_verified"]) == 0, dict(state)
    with db_engine.connect() as connection:
        failures = connection.execute(
            text(
                "SELECT failures FROM auth_failure_counters "
                "WHERE scope=:scope AND identity_hash=:hash"
            ),
            {"scope": _STEP_UP_SCOPE, "hash": identity_hash},
        ).scalar_one()
    assert failures == 4, "失败的 step-up 不得清零账号共享预算"
