"""切换租户（F01 API01）：资格校验 + 换上下文（撤旧发新）。

契约（API-CONTRACT §API01）：POST /auth/switch-tenant 身份 M+CSRF，必须已属于目标
租户，200 SessionView + 新 Cookie 覆写。裁决 3：换上下文不是并行——创建目标租户
新会话与撤销当前会话同一事务（单一活动上下文，DEC11 冻结前候选口径）。
防枚举：租户不存在与未加入（含成员非 active）统一 403 FORBIDDEN 固定文案不区分；
目标租户 archived → 403 TENANT_DISABLED；suspended/expired → 复用
effective_session_mode：管理员得 restricted 会话（权限/菜单按
RESTRICTED_ALLOWED_PERMISSIONS 裁剪，P1 同口径），非管理员 TENANT_DISABLED
（与登录拒绝同口径）。守卫（Origin/CSRF）失败零切换写入。全部虚构合成数据。
双门 RED 判据（Origin/CSRF）：本文件的 403 断言绑 `message` 文案，不只断状态码——
只断 403 时摘掉任一道门都还是 403，分不清失效的是哪一道。守卫用例里跨站负向请求带
**合法** `X-CSRF-Token`：摘掉 Origin 门后请求才能走到 2xx，RED 落点是「门没了」而不是
「撞上下一道门」。RED 分两次单摘、各自还原并核产品文件 hash：① 只摘 Origin 门
（`check_csrf` 里 `same_origin` 的 raise）；② 只摘 token 校验那一行，不碰 Origin 段。
文案「Origin 校验失败」/「CSRF 校验失败」是用户可见契约，改文案时同步改这里。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, text
from support_fixtures import m_login as _m_login

from app import db
from app.modules.identity import security as sec
from app.modules.identity.services import sessions as session_svc
from app.modules.identity.services.common import ServiceError

_ORIGIN = {"Origin": "http://testserver"}
_URL = "/api/v1/auth/switch-tenant"
_PASSWORD = "switch-pass-123"
_LOGIN = "switcher"
_TARGET_LOGIN = "switcher-target"
_UNKNOWN_TENANT = "ghost-tenant-code-000"
# 防枚举固定文案（裁决 3）：租户不存在/未加入/成员非 active 三分支逐字节同形
_UNIFIED_MSG = "无权切换到该租户"
_TENANT_DISABLED_MSG = "租户不可用"
_SESSION_VIEW_KEYS = {
    "member",
    "tenant_code",
    "permissions",
    "menus",
    "expires_at",
    "access_mode",
    "authz_version",
}
_MEMBER_VIEW_KEYS = {"id", "display_name", "organization_id", "status", "role_ids", "version"}
_ADMIN_CUTOFF_CODES = ("members.update", "tenant.read", "domains.read")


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
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _add_membership(
    db_engine,
    tenant_id: str,
    user_id: str,
    *,
    login_name: str,
    status: str = "active",
    now: datetime | None = None,
) -> str:
    member_id = str(uuid.uuid4())
    stamp = now or _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,"
                " status,authz_version) "
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:login_name,:status,1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "status": status,
                "now": stamp,
            },
        )
    return member_id


def _grant_codes(
    db_engine, tenant_id: str, member_id: str, codes: tuple[str, ...], now: datetime
) -> None:
    """给成员挂角色权限码（role_permissions.permission_code 无 FK，自由码字符串）。"""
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
                {
                    "t": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "r": role_id,
                    "code": code,
                }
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


def _seed_menus(db_engine, entries: list[tuple[str, str | None]]) -> None:
    """回填菜单字典：entries = [(code, permission_code|None)]——restricted 裁剪断言用。"""
    base = _now()
    with db_engine.begin() as connection:
        for offset, (code, permission_code) in enumerate(entries):
            connection.execute(
                text(
                    "INSERT INTO menus (id, created_at, updated_at, version, code, parent_code,"
                    " route_name, permission_code, sort)"
                    " VALUES (UNHEX(REPLACE(:id,'-','')), :now, :now, 1, :code, NULL, :route,"
                    " :permission_code, :sort)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "now": base + timedelta(seconds=offset),
                    "code": code,
                    "route": f"route-{code}",
                    "permission_code": permission_code,
                    "sort": offset * 10,
                },
            )


def _seed_session_row(
    db_engine, *, tenant_id: str, membership_id: str, user_id: str, token: str
) -> str:
    """直插一条 active M 会话行（服务层直调用例的当前会话）；返回 session_id。"""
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
                ":exp,:now,1,'normal',0)"
            ),
            {
                "tenant": tenant_id,
                "sid": session_id,
                "user": user_id,
                "member": membership_id,
                "hash": sec.token_hash(token),
                "exp": stamp + timedelta(days=1),
                "now": stamp,
            },
        )
    return session_id


def _session_rows(db_engine, user_id: str) -> list[dict]:
    with db_engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    f"SELECT {_hex_id('tenant_id')} AS tenant_id,"
                    f" {_hex_id('membership_id')} AS membership_id,"
                    f" {_hex_id('user_id')} AS user_id, status, access_mode, authz_version,"
                    " token_hash, expires_at"
                    " FROM auth_sessions WHERE user_id=UNHEX(REPLACE(:u,'-',''))"
                ),
                {"u": user_id},
            ).mappings()
        ]


def _row_by_token(db_engine, token: str) -> dict | None:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                f"SELECT {_hex_id('tenant_id')} AS tenant_id,"
                f" {_hex_id('membership_id')} AS membership_id,"
                f" {_hex_id('user_id')} AS user_id, status, access_mode, authz_version,"
                " token_hash, expires_at"
                " FROM auth_sessions WHERE token_hash=:h"
            ),
            {"h": sec.token_hash(token)},
        ).mappings().first()
    return dict(row) if row is not None else None


def _seed_source(db_engine, make_tenant, make_user):
    """来源租户 + 已知密码 user + active 成员（无管理码 → 免 MFA 直登）。
    返回 (tenant, user, member_id)。"""
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(_PASSWORD))
    member_id = _add_membership(
        db_engine, tenant["id"], user["id"], login_name=_LOGIN, now=user["created_at"]
    )
    return tenant, user, member_id


def _add_target_membership(
    db_engine, target, user, *, status: str = "active", codes: tuple[str, ...] = ()
) -> str:
    member_id = _add_membership(
        db_engine,
        target["id"],
        user["id"],
        login_name=_TARGET_LOGIN,
        status=status,
        now=user["created_at"],
    )
    if codes:
        _grant_codes(db_engine, target["id"], member_id, codes, user["created_at"])
    return member_id


def _login(client, tenant) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"tenant_code": tenant["code"], "username": _LOGIN, "password": _PASSWORD},
        headers=_ORIGIN,
    )
    assert response.status_code == 200, response.text
    token = client.cookies.get("wa_session")
    assert token, "登录后必须下发会话 Cookie"
    return token


def _csrf(client) -> str:
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 200, response.text
    return response.json()["data"]["token"]


def _switch(client, tenant_code: str, csrf: str | None = None):
    headers = dict(_ORIGIN)
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(_URL, json={"tenant_code": tenant_code}, headers=headers)


def _assert_single_untouched_session(db_engine, user, token: str) -> None:
    """守卫/资格拒绝路径的零切换写入：仍是原会话一条且 active、token 未变。"""
    rows = _session_rows(db_engine, user["id"])
    assert len(rows) == 1, rows
    assert rows[0]["status"] == "active"
    assert rows[0]["token_hash"] == sec.token_hash(token)


# ---- happy path：新会话落库 + 原会话同事务撤销 + 旧 Cookie 401 ----


def test_switch_tenant_issues_target_session_and_revokes_previous(
    client, db_engine, make_tenant, make_user
):
    source, user, _source_member = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant()
    target_member = _add_target_membership(db_engine, target, user)
    old_token = _login(client, source)
    me_before = client.get("/api/v1/auth/me")
    assert me_before.status_code == 200, me_before.text
    assert me_before.json()["data"]["tenant_code"] == source["code"]
    csrf = _csrf(client)

    response = _switch(client, target["code"], csrf)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    # 新 Cookie 下发且覆写同名旧值
    set_cookies = response.headers.get_list("set-cookie")
    assert any(value.startswith("wa_session=") for value in set_cookies), set_cookies
    new_token = client.cookies.get("wa_session")
    assert new_token and new_token != old_token

    # 响应信封与 SessionView 键集精确断言（OPENAPI-31 SessionView 白名单）
    body = response.json()
    assert set(body) == {"data", "trace_id"}
    data = body["data"]
    assert set(data) == _SESSION_VIEW_KEYS
    assert data["tenant_code"] == target["code"]
    assert data["access_mode"] == "normal"
    assert data["authz_version"] == 1
    assert data["expires_at"].endswith("Z")
    assert set(data["member"]) == _MEMBER_VIEW_KEYS
    assert data["member"]["id"] == target_member
    assert "_session_id" not in data

    # 落库精确断言：原会话 revoked、新会话 active 归属目标租户（裁决 3 撤旧发新）
    old_row = _row_by_token(db_engine, old_token)
    assert old_row is not None
    assert old_row["status"] == "revoked"
    assert old_row["tenant_id"] == source["id"]
    new_row = _row_by_token(db_engine, new_token)
    assert new_row is not None
    assert new_row["status"] == "active"
    assert new_row["tenant_id"] == target["id"]
    assert new_row["membership_id"] == target_member
    assert new_row["user_id"] == user["id"]
    assert new_row["access_mode"] == "normal"
    assert new_row["authz_version"] == 1
    assert new_row["expires_at"] > _now()
    rows = _session_rows(db_engine, user["id"])
    assert len(rows) == 2
    assert sorted(row["status"] for row in rows) == ["active", "revoked"]

    # 新 Cookie 生效：/auth/me 已是目标租户上下文
    me_after = client.get("/api/v1/auth/me")
    assert me_after.status_code == 200, me_after.text
    assert me_after.json()["data"]["tenant_code"] == target["code"]

    # 旧 Cookie（手动塞回）→ 401：原会话确实服务端撤销，不只是 Cookie 被覆写
    client.cookies.clear()
    client.cookies.set("wa_session", old_token)
    me_old = client.get("/api/v1/auth/me")
    assert me_old.status_code == 401, me_old.text
    assert me_old.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 防枚举：五分支（租户不存在/未加入/invited/disabled/removed）统一 403 同形 ----


def test_switch_tenant_all_five_ineligible_branches_share_identical_403(
    client, db_engine, make_tenant, make_user
):
    source, user, _ = _seed_source(db_engine, make_tenant, make_user)
    plain_target = make_tenant()  # 存在但该 user 未加入
    status_targets = {
        member_status: make_tenant()
        for member_status in ("invited", "disabled", "removed")
    }
    for member_status, tenant in status_targets.items():
        _add_target_membership(db_engine, tenant, user, status=member_status)
    _login(client, source)
    csrf = _csrf(client)

    branches = [
        ("租户不存在", _UNKNOWN_TENANT),
        ("未加入", plain_target["code"]),
        ("invited", status_targets["invited"]["code"]),
        ("disabled", status_targets["disabled"]["code"]),
        ("removed", status_targets["removed"]["code"]),
    ]
    # 五分支两两同形（评审 LOW-1）：全部纳入 canonical 比较——剥 trace_id 后
    # 规范化 JSON 逐字节相等，任一分支文案/码漂移即红灯
    baseline: bytes | None = None
    for reason, tenant_code in branches:
        response = _switch(client, tenant_code, csrf)
        assert response.status_code == 403, (reason, response.text)
        error = response.json()["error"]
        assert error["code"] == "FORBIDDEN", reason
        assert error["message"] == _UNIFIED_MSG, reason
        canonical = _canonical_body(response)
        if baseline is None:
            baseline = canonical
        else:
            assert canonical == baseline, reason

    # 五连拒零切换写入，原会话仍可用
    _assert_single_untouched_session(db_engine, user, client.cookies.get("wa_session"))
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["tenant_code"] == source["code"]


# ---- 查询等量（评审 MEDIUM-2）：租户不存在 vs 未加入语句数对齐 ----


@pytest.fixture()
def query_counter(db_engine, migrated, clean_tables):
    # switch_tenant 经 db.session() 的模块级引擎执行 SQL（与 db_engine 夹具不同实例），
    # 计数器必须挂在服务真正发查询的那个引擎上——test_throttle_timing 同款先例
    counter = {"n": 0, "statements": []}

    def _incr(_conn, _cursor, statement, *_a, **_k):
        counter["n"] += 1
        # 留底语句文本：断言失败时消息直接给出两路径各自 SQL 序列，多的一条一眼定位
        counter["statements"].append(statement)

    probe = db.session()
    try:
        service_engine = probe.get_bind()
    finally:
        probe.close()
    event.listen(service_engine, "before_cursor_execute", _incr)
    yield counter
    event.remove(service_engine, "before_cursor_execute", _incr)


def test_switch_tenant_equalizes_statement_counts_for_unknown_and_non_member(
    client, query_counter, db_engine, make_tenant, make_user
):
    source, _user, _ = _seed_source(db_engine, make_tenant, make_user)
    plain_target = make_tenant()
    _login(client, source)
    csrf = _csrf(client)

    # 路径 A：租户存在、未加入（tenant + membership 两查）
    query_counter["n"] = 0
    query_counter["statements"].clear()
    non_member = _switch(client, plain_target["code"], csrf)
    assert non_member.status_code == 403, non_member.text
    count_non_member = query_counter["n"]
    member_statements = list(query_counter["statements"])

    # 路径 B：租户不存在（补哨兵空查询后与 A 语句数对齐）
    query_counter["n"] = 0
    query_counter["statements"].clear()
    unknown = _switch(client, _UNKNOWN_TENANT, csrf)
    assert unknown.status_code == 403, unknown.text
    count_unknown = query_counter["n"]
    unknown_statements = list(query_counter["statements"])

    # 两失败路径 SQL 次数必须相等（响应体已同形；这里抹平查询数差异消时序 oracle）
    assert count_non_member == count_unknown, (
        count_non_member,
        count_unknown,
        member_statements,
        unknown_statements,
    )


# ---- 资格：目标租户 archived → 403 TENANT_DISABLED ----


def test_switch_tenant_archived_target_returns_tenant_disabled(
    client, db_engine, make_tenant, make_user
):
    _source, user, _ = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant(status="archived")
    _add_target_membership(db_engine, target, user)
    _login(client, _source)
    csrf = _csrf(client)

    response = _switch(client, target["code"], csrf)
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "TENANT_DISABLED"
    assert error["message"] == _TENANT_DISABLED_MSG
    _assert_single_untouched_session(db_engine, user, client.cookies.get("wa_session"))


# ---- 资格：suspended/expired 管理员 → 200 restricted（权限/菜单 P1 裁剪口径） ----


@pytest.mark.parametrize("target_status", ["suspended", "expired"])
def test_switch_tenant_suspended_or_expired_target_issues_restricted(
    client, db_engine, make_tenant, make_user, target_status
):
    source, user, source_member = _seed_source(db_engine, make_tenant, make_user)
    # 裁剪前对照（评审 MEDIUM-1）：源成员授予 tenant.read+members.read（非管理码，
    # 免 MFA 直登），normal 会话必须两菜单全可见——否则"裁剪后只剩一个"证明不了裁剪
    _grant_codes(
        db_engine, source["id"], source_member, ("tenant.read", "members.read"),
        user["created_at"],
    )
    target = make_tenant(status=target_status)
    # 目标授予含 members.read 的管理码全集（members.update ∈ ADMIN_PERMISSIONS）：
    # 未裁剪时两菜单都该可见，restricted 交集裁剪后才只剩 menu.dashboard
    target_member = _add_target_membership(
        db_engine, target, user, codes=_ADMIN_CUTOFF_CODES + ("members.read",)
    )
    _seed_menus(
        db_engine,
        [("menu.dashboard", "tenant.read"), ("menu.members", "members.read")],
    )
    old_token = _login(client, source)
    # 源会话置"已完成 step-up"的已验证态：目标是管理员上下文，未验证的直登会话会被
    # DEC11 ② 闸改判 403；闸本身由 test_mfa_step_up 单独覆盖，本例聚焦 restricted 裁剪
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE auth_sessions SET mfa_verified=1 WHERE token_hash=:h"),
            {"h": sec.token_hash(old_token)},
        )

    # 对照：裁剪前（normal 会话、持两菜单所需权限）菜单集与权限集
    me_before = client.get("/api/v1/auth/me")
    assert me_before.status_code == 200, me_before.text
    uncropped_menus = {row["code"] for row in me_before.json()["data"]["menus"]}
    assert uncropped_menus == {"menu.dashboard", "menu.members"}
    assert {"tenant.read", "members.read"} <= set(me_before.json()["data"]["permissions"])

    csrf = _csrf(client)
    response = _switch(client, target["code"], csrf)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["tenant_code"] == target["code"]
    assert data["access_mode"] == "restricted"
    # 权限裁剪同 P1：交集只剩 RESTRICTED_ALLOWED_PERMISSIONS 命中项
    assert set(data["permissions"]) == {"tenant.read", "domains.read"}
    # 菜单同口径过滤：裁剪后可见集 = 裁剪前 − {menu.members}（members.read 已被裁）
    visible_menus = {row["code"] for row in data["menus"]}
    assert visible_menus == {"menu.dashboard"}
    assert uncropped_menus - visible_menus == {"menu.members"}

    new_token = client.cookies.get("wa_session")
    assert new_token and new_token != old_token
    new_row = _row_by_token(db_engine, new_token)
    assert new_row is not None
    assert new_row["status"] == "active"
    assert new_row["tenant_id"] == target["id"]
    assert new_row["membership_id"] == target_member
    assert new_row["access_mode"] == "restricted"
    old_row = _row_by_token(db_engine, old_token)
    assert old_row is not None and old_row["status"] == "revoked"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["access_mode"] == "restricted"


# ---- 评审 HIGH-1 回归：sticky 只属同会话读侧，签发评估按新会话口径 ----


def test_switch_tenant_restricted_source_cannot_bypass_target_admin_gate(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """受限源会话（源租户 suspended 管理员）切目标租户 suspended 且本人非管理员：
    必须 403——sticky 跨上下文传入会让源受限状态绕过目标闸（评审 HIGH-1）；
    对照：目标内授予管理码 → 200 restricted。"""
    source_tenant = make_tenant(status="suspended")
    source, source_csrf, _source_member, user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=_ADMIN_CUTOFF_CODES,
        tenant=source_tenant,
    )
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["access_mode"] == "restricted"

    target = make_tenant(status="suspended")
    target_member = _add_target_membership(db_engine, target, user)  # 目标内非管理员

    bypass = _switch(client, target["code"], source_csrf)
    assert bypass.status_code == 403, bypass.text
    assert bypass.json()["error"]["code"] == "TENANT_DISABLED"
    assert bypass.json()["error"]["message"] == _TENANT_DISABLED_MSG
    # 拒绝零写入：仍是源 restricted 会话一条，未签发目标会话
    _assert_single_untouched_session(db_engine, user, client.cookies.get("wa_session"))
    me_still = client.get("/api/v1/auth/me")
    assert me_still.status_code == 200, me_still.text
    assert me_still.json()["data"]["tenant_code"] == source["code"]
    assert me_still.json()["data"]["access_mode"] == "restricted"

    # 对照：同一受限源会话，目标内授予管理码 → 200 且 restricted（合法降级通道）
    _grant_codes(
        db_engine, target["id"], target_member, _ADMIN_CUTOFF_CODES, user["created_at"]
    )
    allowed = _switch(client, target["code"], source_csrf)
    assert allowed.status_code == 200, allowed.text
    data = allowed.json()["data"]
    assert data["tenant_code"] == target["code"]
    assert data["access_mode"] == "restricted"
    assert set(data["permissions"]) == {"tenant.read", "domains.read"}
    rows = _session_rows(db_engine, user["id"])
    assert len(rows) == 2, rows
    assert sorted(row["status"] for row in rows) == ["active", "revoked"]
    new_row = _row_by_token(db_engine, client.cookies.get("wa_session"))
    assert new_row is not None
    assert new_row["tenant_id"] == target["id"]
    assert new_row["membership_id"] == target_member
    assert new_row["access_mode"] == "restricted"


# ---- 资格：suspended 非管理员 → effective_session_mode 返 None → TENANT_DISABLED ----


def test_switch_tenant_non_admin_on_suspended_target_rejected(
    client, db_engine, make_tenant, make_user
):
    _source, user, _ = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant(status="suspended")
    _add_target_membership(db_engine, target, user)  # 无任何权限码 → 非管理员
    _login(client, _source)
    csrf = _csrf(client)

    response = _switch(client, target["code"], csrf)
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "TENANT_DISABLED"
    assert error["message"] == _TENANT_DISABLED_MSG
    _assert_single_untouched_session(db_engine, user, client.cookies.get("wa_session"))


# ---- 守卫：Origin/CSRF 拒绝零切换写入 ----


def test_switch_tenant_enforces_origin_and_csrf_without_writes(
    client, db_engine, make_tenant, make_user
):
    source, user, _ = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant()
    _add_target_membership(db_engine, target, user)
    old_token = _login(client, source)
    csrf = _csrf(client)

    cross_origin = client.post(
        "/api/v1/auth/switch-tenant",
        json={"tenant_code": target["code"]},
        headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf},
    )
    assert cross_origin.status_code == 403, cross_origin.text
    assert cross_origin.json()["error"]["code"] == "FORBIDDEN"
    # 跨站负向带的是**合法** X-CSRF-Token：文案必须是 Origin 门那一句，
    # 否则摘掉 Origin 门的 RED 会落到 CSRF 门上，分不清是哪道门失效
    assert cross_origin.json()["error"]["message"] == "Origin 校验失败"

    missing_origin = client.post("/api/v1/auth/switch-tenant", json={"tenant_code": target["code"]})
    assert missing_origin.status_code == 403, missing_origin.text
    assert missing_origin.json()["error"]["code"] == "FORBIDDEN"
    assert missing_origin.json()["error"]["message"] == "Origin 校验失败"

    missing_csrf = client.post(
        "/api/v1/auth/switch-tenant", json={"tenant_code": target["code"]}, headers=_ORIGIN
    )
    assert missing_csrf.status_code == 403, missing_csrf.text
    assert missing_csrf.json()["error"]["message"] == "CSRF 校验失败"

    wrong_csrf = client.post(
        "/api/v1/auth/switch-tenant",
        json={"tenant_code": target["code"]},
        headers={**_ORIGIN, "X-CSRF-Token": "0" * 32},
    )
    assert wrong_csrf.status_code == 403, wrong_csrf.text
    assert wrong_csrf.json()["error"]["message"] == "CSRF 校验失败"

    # 四类拒绝全部先于服务层：零新会话、原会话未撤销
    _assert_single_untouched_session(db_engine, user, old_token)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["tenant_code"] == source["code"]


def test_switch_tenant_requires_authentication(client, make_tenant):
    target = make_tenant()
    client.cookies.clear()

    response = client.post(_URL, json={"tenant_code": target["code"]}, headers=_ORIGIN)
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- DTO：extra=forbid、V(32)、必填——拒绝零切换写入 ----


def test_switch_tenant_validates_dto_without_writes(
    client, db_engine, make_tenant, make_user
):
    _source, user, _ = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant()
    _add_target_membership(db_engine, target, user)
    _login(client, _source)
    csrf = _csrf(client)
    headers = {**_ORIGIN, "X-CSRF-Token": csrf}

    missing_field = client.post(_URL, json={}, headers=headers)
    assert missing_field.status_code == 422, missing_field.text
    assert missing_field.json()["error"]["code"] == "VALIDATION_FAILED"

    empty_code = client.post(_URL, json={"tenant_code": ""}, headers=headers)
    assert empty_code.status_code == 422, empty_code.text
    assert empty_code.json()["error"]["code"] == "VALIDATION_FAILED"

    too_long = client.post(_URL, json={"tenant_code": "t" * 33}, headers=headers)
    assert too_long.status_code == 422, too_long.text

    extra_field = client.post(
        _URL, json={"tenant_code": target["code"], "force": True}, headers=headers
    )
    assert extra_field.status_code == 422, extra_field.text
    assert extra_field.json()["error"]["code"] == "VALIDATION_FAILED"

    _assert_single_untouched_session(db_engine, user, client.cookies.get("wa_session"))


# ---- 服务层直调：当前会话缺失 / 用户停用 / 已撤销会话回滚零追加 ----


def test_switch_tenant_service_rejects_unknown_current_session():
    with pytest.raises(ServiceError) as excinfo:
        session_svc.switch_tenant(str(uuid.uuid4()), "any-tenant-code")
    error = excinfo.value
    assert (error.code, error.status_code) == ("AUTH_REQUIRED", 401)


def test_switch_tenant_service_rejects_disabled_user(db_engine, make_tenant, make_user):
    source, user, source_member = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant()
    _add_target_membership(db_engine, target, user)
    session_id = _seed_session_row(
        db_engine,
        tenant_id=source["id"],
        membership_id=source_member,
        user_id=user["id"],
        token="direct-disabled-user-token-0123456789ab",
    )
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET disabled=1 WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        )

    # 会话行仍 active，但账号已停用：服务层拒发新会话（401，读侧同口径）
    with pytest.raises(ServiceError) as excinfo:
        session_svc.switch_tenant(session_id, target["code"])
    error = excinfo.value
    assert (error.code, error.status_code) == ("AUTH_REQUIRED", 401)
    rows = _session_rows(db_engine, user["id"])
    assert len(rows) == 1 and rows[0]["status"] == "active"


def test_switch_tenant_service_revoked_current_rolls_back_new_session(
    db_engine, make_tenant, make_user
):
    source, user, source_member = _seed_source(db_engine, make_tenant, make_user)
    target = make_tenant()
    _add_target_membership(db_engine, target, user)
    token = "direct-revoked-current-token-0123456789ab"
    session_id = _seed_session_row(
        db_engine,
        tenant_id=source["id"],
        membership_id=source_member,
        user_id=user["id"],
        token=token,
    )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth_sessions SET status='revoked' "
                "WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"t": source["id"], "id": session_id},
        )

    # 撤销 CAS（WHERE status='active'）落空 → 整体回滚：新会话不得残留（换上下文原子性）
    with pytest.raises(ServiceError) as excinfo:
        session_svc.switch_tenant(session_id, target["code"])
    error = excinfo.value
    assert (error.code, error.status_code) == ("SESSION_REVOKED", 401)
    rows = _session_rows(db_engine, user["id"])
    assert len(rows) == 1, rows
    assert rows[0]["status"] == "revoked"
    assert rows[0]["token_hash"] == sec.token_hash(token)
