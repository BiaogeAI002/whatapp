"""AC01.01 + API-CONTRACT §API01 五行为验收矩阵（T02-P5 收官）。

断言清单以 docs/quality/ACCEPTANCE.md AC01.01 行与 §API01 五行为准，全部经 HTTP
路由取证、数据虚构：
- password-resets 全流程：命中/未命中 canonical 逐字节同形（防枚举）+ confirm 后
  argon2 轮换、同一自然人跨租户 M 会话与 P 会话全数落库 revoked、S 会话读侧
  惰性置 expired（P4 三重绑定第二腿连带）、旧 Cookie /auth/me 与 /platform-auth/me
  401；L3 分型重放 409 / 未知 404 / 过期 410；
- switch-tenant 全分支：五分支（租户不存在/未加入/invited/disabled/removed）
  统一 403 canonical 同形、archived 403 TENANT_DISABLED、active 200 换上下文
  （撤旧发新 + 旧 Cookie 401）、suspended 目标管理员 200 restricted 降级、
  受限源会话不得绕过目标租户闸（评审 HIGH-1 回归）；
- sessions 列表四键白名单 + token 缺席 + 跨租户/他人行不出现；撤销五态：
  本人 204 / 授权管理员 204 / 无权 403 零写入 / 越租户 404（与未知同形）/
  重复撤销两型——管理员重撤他人 → 401 SESSION_REVOKED、撤己当前后重 DELETE →
  401 AUTH_REQUIRED 分型（评审 LOW-3 显式断言）。
O 面节流（记账 2）：同 tenant|email 恒计数 5 次后 429，命中/未命中同形。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy import text
from support_fixtures import m_login as _m_login
from support_fixtures import p_login as _p_login

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_RESET_URL = "/api/v1/auth/password-resets"
_CONFIRM_URL = "/api/v1/auth/password-resets/confirm"
_SWITCH_URL = "/api/v1/auth/switch-tenant"
_LIST_URL = "/api/v1/auth/sessions"
_PASSWORD = "correct-password-123"
_NEW_PASSWORD = "rotated-pass-789"
_OWNER_EMAIL = "reset.owner@example.com"
_GHOST_EMAIL = "ghost.user@example.com"
_UNKNOWN_TENANT = "ghost-tenant-acc-000"
_UNIFIED_SWITCH_MSG = "无权切换到该租户"
_TENANT_DISABLED_MSG = "租户不可用"
_FIXED_CONSUMED_MSG = "重置令牌已被使用"
_FIXED_EXPIRED_MSG = "重置令牌已过期"
_FIXED_INVALID_MSG = "重置令牌不存在或已失效"
_ITEM_KEYS = {"id", "status", "expires_at", "last_seen_at"}
_SESSION_VIEW_KEYS = {
    "member",
    "tenant_code",
    "permissions",
    "menus",
    "expires_at",
    "access_mode",
    "authz_version",
}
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
    # trace_id 每请求不同（契约信封字段，不含业务信息）：剥离后其余字节必须逐字节相等
    payload = response.json()
    payload.pop("trace_id", None)
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _capture_tokens(monkeypatch) -> list[str]:
    """明文令牌不回显（裁决 5）：截取 new_session_token 产出供测试取用。

    必须在全部登录/换会话/S 签发之后再挂——issue_session、S 签发同走该生成器。
    """
    captured: list[str] = []
    original = sec.new_session_token

    def _capture() -> str:
        token = original()
        captured.append(token)
        return token

    monkeypatch.setattr(sec, "new_session_token", _capture)
    return captured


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


def _request_reset(client, tenant_code: str, email: str):
    return client.post(
        _RESET_URL, json={"tenant_code": tenant_code, "email": email}, headers=_ORIGIN
    )


def _confirm(client, token: str, new_password: str = _NEW_PASSWORD):
    return client.post(
        _CONFIRM_URL,
        json={"token": token, "new_password": new_password},
        headers=_ORIGIN,
    )


def _seed_reset_row(db_engine, *, user_id: str, token: str, expires_delta: timedelta) -> None:
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO password_reset_tokens "
                "(id,created_at,updated_at,version,user_id,token_hash,expires_at,consumed_at) "
                " VALUES (UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),:hash,:exp,NULL)"
            ),
            {
                "id": str(uuid.uuid4()),
                "now": stamp,
                "user": user_id,
                "hash": sec.token_hash(token),
                "exp": stamp + expires_delta,
            },
        )


def _seed_auth_session(
    db_engine, *, tenant_id: str, membership_id: str, user_id: str, token: str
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


def _session_id_by_token(db_engine, token: str) -> str:
    with db_engine.connect() as connection:
        session_id = connection.execute(
            text(f"SELECT {_hex_id('id')} FROM auth_sessions WHERE token_hash=:h"),
            {"h": sec.token_hash(token)},
        ).scalar_one()
    return str(session_id)


def _session_row(db_engine, session_id: str) -> dict:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                f"SELECT {_hex_id('tenant_id')} AS tenant_id, status, token_hash, updated_at,"
                " expires_at"
                " FROM auth_sessions WHERE id=UNHEX(REPLACE(:sid,'-',''))"
            ),
            {"sid": session_id},
        ).mappings().first()
    assert row is not None, session_id
    return dict(row)


def _auth_session_statuses(db_engine, user_id: str) -> list[tuple[str, str]]:
    with db_engine.connect() as connection:
        return [
            (tenant_id, status)
            for tenant_id, status in connection.execute(
                text(
                    f"SELECT {_hex_id('tenant_id')}, status FROM auth_sessions"
                    " WHERE user_id=UNHEX(REPLACE(:u,'-',''))"
                ),
                {"u": user_id},
            )
        ]


def _platform_session_statuses(db_engine, user_id: str) -> list[str]:
    with db_engine.connect() as connection:
        return [
            status
            for (status,) in connection.execute(
                text(
                    "SELECT ps.status FROM platform_sessions ps"
                    " JOIN platform_memberships pm ON pm.id = ps.platform_membership_id"
                    " WHERE pm.user_id=UNHEX(REPLACE(:u,'-',''))"
                ),
                {"u": user_id},
            )
        ]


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


def _switch(client, tenant_code: str, csrf: str):
    return client.post(
        _SWITCH_URL,
        json={"tenant_code": tenant_code},
        headers={**_ORIGIN, "X-CSRF-Token": csrf},
    )


def _delete(client, session_id: str, csrf: str):
    return client.delete(f"{_LIST_URL}/{session_id}", headers={**_ORIGIN, "X-CSRF-Token": csrf})


# ---- reset 全流程：防枚举 canonical 同形 + confirm 吊销跨租户 M/P + S 连带 + L3 分型 ----


def test_ac0101_password_reset_revokes_cross_tenant_m_p_and_s_sessions(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
    monkeypatch,
):
    # 同一自然人持三面会话：租户 A 的 M（HTTP 登录）+ 种子跨租户 M（租户 B）+
    # P（真实 platform-auth 登录）+ 由 P 换发的 S——改密是全局凭据变更（裁决 2），
    # 吊销必须横跨 M/P 两表，S 走 P4 读侧三重绑定第二腿惰性失效
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        email_normalized=_OWNER_EMAIL,
        password_hash=sec.hash_password(_PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
    )
    tenant_a, _m_csrf, member_a, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(),
        login_name="reset-owner",
        user=user,
        password=_PASSWORD,
    )
    token_a = client.cookies.get("wa_session")
    assert token_a

    # 跨租户第二条 M 会话（直插种子：登录会覆盖 Cookie，两条须同时 active）
    tenant_b = make_tenant()
    member_b = _add_membership(
        db_engine, tenant_b["id"], user["id"], login_name="reset-owner-b"
    )
    token_b = "cross-tenant-reset-token-AbCdEf0123456789"
    _seed_auth_session(
        db_engine,
        tenant_id=tenant_b["id"],
        membership_id=member_b,
        user_id=user["id"],
        token=token_b,
    )

    # P 会话（真实 challenge + TOTP 验证）+ grant 换发 S：S 读在改密前必须活着
    p_csrf, _, p_member_id, _ = _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        user=user,
        secret=secret,
        password=_PASSWORD,
    )
    p_token = client.cookies.get("wa_platform_session")
    assert p_token, "P 登录必须下发独立 Cookie"
    grant = make_support_grant(
        tenant_id=tenant_a["id"],
        support_user_id=p_member_id,
        resource_scope=f'{{"member_ids": ["{member_a}"]}}',
    )
    issued = client.post(
        f"/api/v1/tenants/{tenant_a['id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers={**_ORIGIN, "X-CSRF-Token": p_csrf},
    )
    assert issued.status_code == 201, issued.text
    s_token = client.cookies.get("wa_support_session")
    assert s_token, "换 S 会话必须下发独立 Cookie"
    alive = client.get("/api/v1/support/members")
    assert alive.status_code == 200, alive.text
    assert member_a in [row["id"] for row in alive.json()["data"]]
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.get("/api/v1/platform-auth/me").status_code == 200

    # 防枚举：命中/未命中对调用方完全同形（剥 trace_id 逐字节相等），响应体不含明文 token
    captured = _capture_tokens(monkeypatch)
    hit = _request_reset(client, tenant_a["code"], user["email_normalized"])
    assert hit.status_code == 202, hit.text
    assert hit.json()["data"] == {"received": True}
    assert len(captured) == 1
    reset_token = captured[0]
    assert reset_token not in hit.text
    misses = [
        (tenant_a["code"], _GHOST_EMAIL),
        (_UNKNOWN_TENANT, user["email_normalized"]),
        (tenant_a["code"], "typo.owner@example.com"),
    ]
    for miss_code, miss_email in misses:
        miss = _request_reset(client, miss_code, miss_email)
        assert miss.status_code == 202, miss.text
        assert _canonical_body(miss) == _canonical_body(hit), (miss_code, miss_email)
        assert reset_token not in miss.text
    assert len(captured) == 1, "未命中不得生成令牌明文"

    confirmed = _confirm(client, reset_token)
    assert confirmed.status_code == 204, confirmed.text
    assert confirmed.content == b""

    # 密码确实轮换（argon2 真验新密码、旧密码失效）
    with db_engine.connect() as connection:
        stored_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert sec.verify_password(stored_hash, _NEW_PASSWORD)
    assert not sec.verify_password(stored_hash, _PASSWORD)

    # 裁决 2 落库：该 user 名下 M 会话（两租户）与 P 会话全数 revoked
    m_rows = _auth_session_statuses(db_engine, user["id"])
    assert len(m_rows) == 2, m_rows
    assert {tenant_id for tenant_id, _ in m_rows} == {tenant_a["id"], tenant_b["id"]}
    assert all(status == "revoked" for _, status in m_rows)
    assert _platform_session_statuses(db_engine, user["id"]) == ["revoked"]

    # 三面旧 Cookie 全部失效：当前 M、手工塞回的跨租户 M、P、S（连带惰性 expired）
    assert client.get("/api/v1/auth/me").status_code == 401
    _as(client, token_b)
    cross = client.get("/api/v1/auth/me")
    assert cross.status_code == 401, cross.text
    assert cross.json()["error"]["code"] == "AUTH_REQUIRED"

    client.cookies.clear()
    client.cookies.set("wa_platform_session", p_token)
    p_read = client.get("/api/v1/platform-auth/me")
    assert p_read.status_code == 401, p_read.text
    assert p_read.json()["error"]["code"] == "AUTH_REQUIRED"

    client.cookies.clear()
    client.cookies.set("wa_support_session", s_token)
    s_read = client.get("/api/v1/support/members")
    assert s_read.status_code == 401, s_read.text
    assert s_read.json()["error"]["code"] == "AUTH_REQUIRED"
    with db_engine.connect() as connection:
        s_status = connection.execute(
            text("SELECT status FROM support_sessions WHERE token_hash=:h"),
            {"h": sec.token_hash(s_token)},
        ).scalar_one()
    assert s_status == "expired", "P 会话被吊销后 S 读侧必须惰性置 expired（P4 机制）"

    # L3 分型：重放 409 / 未知 404 / 过期 410（过期行不被消费）
    replay = _confirm(client, reset_token, new_password="second-rotate-pass-9")
    assert replay.status_code == 409, replay.text
    assert replay.json()["error"]["code"] == "STATE_CONFLICT"
    assert replay.json()["error"]["message"] == _FIXED_CONSUMED_MSG
    unknown = _confirm(client, "never-issued-reset-token-0123456789")
    assert unknown.status_code == 404, unknown.text
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert unknown.json()["error"]["message"] == _FIXED_INVALID_MSG
    expired_token = "expired-acceptance-reset-token-0123456789"
    _seed_reset_row(
        db_engine, user_id=user["id"], token=expired_token, expires_delta=timedelta(minutes=-1)
    )
    expired = _confirm(client, expired_token)
    assert expired.status_code == 410, expired.text
    assert expired.json()["error"]["code"] == "TOKEN_EXPIRED"
    assert expired.json()["error"]["message"] == _FIXED_EXPIRED_MSG
    with db_engine.connect() as connection:
        consumed = connection.execute(
            text("SELECT consumed_at FROM password_reset_tokens WHERE token_hash=:h"),
            {"h": sec.token_hash(expired_token)},
        ).scalar_one()
    assert consumed is None, "过期行不得被消费"


# ---- switch：五分支 canonical 同形 + archived 403 + active 200 换上下文撤旧发新 ----


def test_ac0101_switch_tenant_unified_403_archived_and_active_swap(
    client, db_engine, make_tenant, make_user
):
    tenant, source_csrf, _, user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    source_token = client.cookies.get("wa_session")
    assert source_token
    plain_target = make_tenant()  # 存在但该 user 未加入
    status_targets = {
        member_status: make_tenant()
        for member_status in ("invited", "disabled", "removed")
    }
    for member_status, target in status_targets.items():
        _add_membership(
            db_engine, target["id"], user["id"], login_name=f"sw-{member_status}",
            status=member_status,
        )
    archived_target = make_tenant(status="archived")
    _add_membership(
        db_engine, archived_target["id"], user["id"], login_name="sw-archived"
    )

    # 五分支两两 canonical 同形（剥 trace_id 逐字节相等）：任一分支文案/码漂移即红灯
    branches = [
        ("租户不存在", _UNKNOWN_TENANT),
        ("未加入", plain_target["code"]),
        ("invited", status_targets["invited"]["code"]),
        ("disabled", status_targets["disabled"]["code"]),
        ("removed", status_targets["removed"]["code"]),
    ]
    baseline: bytes | None = None
    for reason, tenant_code in branches:
        response = _switch(client, tenant_code, source_csrf)
        assert response.status_code == 403, (reason, response.text)
        error = response.json()["error"]
        assert error["code"] == "FORBIDDEN", reason
        assert error["message"] == _UNIFIED_SWITCH_MSG, reason
        canonical = _canonical_body(response)
        if baseline is None:
            baseline = canonical
        else:
            assert canonical == baseline, reason

    # archived 目标：即使成员 active 也恒拒（TENANT_DISABLED，与五分支不同码）
    archived = _switch(client, archived_target["code"], source_csrf)
    assert archived.status_code == 403, archived.text
    assert archived.json()["error"]["code"] == "TENANT_DISABLED"
    assert archived.json()["error"]["message"] == _TENANT_DISABLED_MSG

    # active 目标 → 200 换上下文：新 Cookie + 原会话落库 revoked + 旧 Cookie 401
    active_target = make_tenant()
    _add_membership(db_engine, active_target["id"], user["id"], login_name="sw-active")
    swapped = _switch(client, active_target["code"], source_csrf)
    assert swapped.status_code == 200, swapped.text
    assert swapped.headers["cache-control"] == "no-store"
    set_cookies = swapped.headers.get_list("set-cookie")
    assert any(value.startswith("wa_session=") for value in set_cookies), set_cookies
    new_token = client.cookies.get("wa_session")
    assert new_token and new_token != source_token
    data = swapped.json()["data"]
    assert set(data) == _SESSION_VIEW_KEYS
    assert data["tenant_code"] == active_target["code"]
    assert data["access_mode"] == "normal"

    # 落库：原会话 revoked、新会话 active 归属目标租户（裁决 3 撤旧发新）
    rows = _auth_session_statuses(db_engine, user["id"])
    assert len(rows) == 2, rows
    assert sorted(status for _, status in rows) == ["active", "revoked"]
    new_sid = _session_id_by_token(db_engine, new_token)
    assert _session_row(db_engine, new_sid)["tenant_id"] == active_target["id"]
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["tenant_code"] == active_target["code"]
    _as(client, source_token)
    old = client.get("/api/v1/auth/me")
    assert old.status_code == 401, old.text
    assert old.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- switch：suspended 目标管理员 200 restricted 降级 + 受限源不绕过目标闸（HIGH-1 回归）----


def test_ac0101_switch_tenant_restricted_downgrade_and_source_gate_regression(
    client, db_engine, make_tenant, make_user
):
    _source, source_csrf, _, user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    # 源会话置"已完成 step-up"的已验证态：目标是管理员上下文，未验证的直登会话会被
    # DEC11 ② 闸改判 403；闸本身由 test_mfa_step_up 单独覆盖，本例聚焦 restricted 降级
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE auth_sessions SET mfa_verified=1 WHERE token_hash=:h"),
            {"h": sec.token_hash(client.cookies.get("wa_session"))},
        )

    # 降级分支：suspended 目标 + 目标内管理码 → 200 且 access_mode=restricted
    suspended_target = make_tenant(status="suspended")
    target_member = _add_membership(
        db_engine, suspended_target["id"], user["id"], login_name="sw-restricted"
    )
    _grant_codes(
        db_engine, suspended_target["id"], target_member, _ADMIN_CUTOFF_CODES,
        user["created_at"],
    )
    downgraded = _switch(client, suspended_target["code"], source_csrf)
    assert downgraded.status_code == 200, downgraded.text
    data = downgraded.json()["data"]
    assert data["tenant_code"] == suspended_target["code"]
    assert data["access_mode"] == "restricted"
    assert set(data["permissions"]) == {"tenant.read", "domains.read"}

    # HIGH-1 回归：此刻源会话已是 restricted——切往 suspended 且本人非管理员的目标
    # 必须 403（sticky 不得跨上下文绕过目标闸），拒绝零写入
    csrf_after = _csrf(client)
    gated = make_tenant(status="suspended")
    _add_membership(db_engine, gated["id"], user["id"], login_name="sw-gated")
    bypass = _switch(client, gated["code"], csrf_after)
    assert bypass.status_code == 403, bypass.text
    assert bypass.json()["error"]["code"] == "TENANT_DISABLED"
    assert bypass.json()["error"]["message"] == _TENANT_DISABLED_MSG
    rows = _auth_session_statuses(db_engine, user["id"])
    assert len(rows) == 2, rows
    assert sorted(status for _, status in rows) == ["active", "revoked"]
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["tenant_code"] == suspended_target["code"]
    assert me.json()["data"]["access_mode"] == "restricted"

    # 对照：同一受限源会话，目标内授予管理码 → 合法降级通道 200 restricted
    with db_engine.connect() as connection:
        gated_member = str(
            connection.execute(
                text(
                    f"SELECT {_hex_id('id')} FROM memberships"
                    " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                    " AND user_id=UNHEX(REPLACE(:u,'-',''))"
                ),
                {"t": gated["id"], "u": user["id"]},
            ).scalar_one()
        )
    _grant_codes(db_engine, gated["id"], gated_member, _ADMIN_CUTOFF_CODES, user["created_at"])
    allowed = _switch(client, gated["code"], _csrf(client))
    assert allowed.status_code == 200, allowed.text
    allowed_data = allowed.json()["data"]
    assert allowed_data["tenant_code"] == gated["code"]
    assert allowed_data["access_mode"] == "restricted"
    rows = _auth_session_statuses(db_engine, user["id"])
    assert len(rows) == 3, rows
    assert sorted(status for _, status in rows) == ["active", "revoked", "revoked"]


# ---- sessions：列表四键白名单 + token/跨租户缺席 + 撤销五态（含 item 14 分型）----


def test_ac0101_sessions_list_whitelist_and_revoke_five_states(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, _a_csrf, _, user = _m_login(
        client, db_engine, make_tenant, make_user, None, codes=()
    )
    token_1 = client.cookies.get("wa_session")
    token_2 = _login_again(client, tenant, user)
    sid_1 = _session_id_by_token(db_engine, token_1)
    sid_2 = _session_id_by_token(db_engine, token_2)

    # 同租户另一用户（他人会话，无权面目标）+ 同用户跨租户会话（列表圈定回归）
    _b = _m_login(
        client, db_engine, make_tenant, make_user, None,
        tenant=tenant, login_name="bob", codes=(),
    )
    token_b = client.cookies.get("wa_session")
    sid_b = _session_id_by_token(db_engine, token_b)
    other_tenant = make_tenant()
    other_member = _add_membership(
        db_engine, other_tenant["id"], user["id"], login_name="acc-cross"
    )
    token_x = "cross-list-acceptance-token-0123456789abcdef"
    sid_x = _seed_auth_session(
        db_engine,
        tenant_id=other_tenant["id"],
        membership_id=other_member,
        user_id=user["id"],
        token=token_x,
    )

    # 授权管理员登录须在任何 _as 之前完成并当场取 Cookie——_as 写入无域名 Cookie，
    # 之后再登录会让 httpx jar 同名双份，cookies.get 抛 CookieConflictError
    tenant, admin_csrf, _, _ = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        tenant=tenant, login_name="root", codes=("members.update",),
    )
    admin_token = client.cookies.get("wa_session")
    assert admin_token

    # 列表：恒本人本租户全量；四键白名单、token 缺席、他人/跨租户行不出现
    _as(client, token_2)
    listing = client.get(_LIST_URL)
    assert listing.status_code == 200, listing.text
    payload = listing.json()
    assert set(payload) == {"data", "page", "trace_id"}
    assert payload["page"] == {"limit": 100, "next_cursor": None}
    rows = payload["data"]
    ids = [row["id"] for row in rows]
    assert {sid_1, sid_2} <= set(ids), ids
    assert sid_b not in ids, "他人会话不得出现在本人列表"
    assert sid_x not in ids, "跨租户行不得出现在本租户列表"
    for row in rows:
        assert set(row) == _ITEM_KEYS, row
        assert row["status"] in {"active", "revoked", "expired"}
    body_text = listing.text
    for secret_value in (token_1, token_2, token_b, token_x):
        assert secret_value not in body_text, "token 明文不得出网"
    assert "token_hash" not in body_text

    # 五态① 无权：本人无 members.update 撤他人 → 403 零写入
    a_csrf = _csrf(client)
    b_before = _session_row(db_engine, sid_b)
    denied = _delete(client, sid_b, a_csrf)
    assert denied.status_code == 403, denied.text
    error = denied.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert error["message"] == "权限不足"
    assert _session_row(db_engine, sid_b) == b_before, "403 必须零写入"

    # 五态④ 越租户与未知目标同形 404（防枚举），越租户目标零写入
    x_before = _session_row(db_engine, sid_x)
    unknown_sid = str(uuid.uuid4())
    unknown = _delete(client, unknown_sid, a_csrf)
    assert unknown.status_code == 404, unknown.text
    cross = _delete(client, sid_x, a_csrf)
    assert cross.status_code == 404, cross.text
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert cross.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert _canonical_body(unknown) == _canonical_body(cross)
    assert _session_row(db_engine, sid_x) == x_before

    # 五态② 授权管理员（members.update 种子码）撤他人 → 204 + 被撤 Cookie 401
    # 管理员登录已在列表断言之前完成（admin_token/admin_csrf 预取），此处仅切 Cookie
    _as(client, admin_token)
    revoked_other = _delete(client, sid_b, admin_csrf)
    assert revoked_other.status_code == 204, revoked_other.text
    assert revoked_other.content == b""
    assert _session_row(db_engine, sid_b)["status"] == "revoked"
    _as(client, token_b)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert _session_row(
        db_engine, _session_id_by_token(db_engine, admin_token)
    )["status"] == "active"

    # 五态⑤a 重复撤销（管理员面，操作者会话仍活）→ 401 SESSION_REVOKED 分型
    _as(client, admin_token)
    repeat_other = _delete(client, sid_b, admin_csrf)
    assert repeat_other.status_code == 401, repeat_other.text
    repeat_error = repeat_other.json()["error"]
    assert repeat_error["code"] == "SESSION_REVOKED"
    assert repeat_error["message"] == "会话已失效"

    # 五态③ 本人撤自己当前会话 → 204；item 14：随即重 DELETE 必须 401 且
    # 分型为 AUTH_REQUIRED（操作者 Cookie 已死、认证层先拒），与 SESSION_REVOKED 区分
    _as(client, token_2)
    self_csrf = _csrf(client)
    revoke_self = _delete(client, sid_2, self_csrf)
    assert revoke_self.status_code == 204, revoke_self.text
    assert _session_row(db_engine, sid_2)["status"] == "revoked"
    repeat_self = _delete(client, sid_2, self_csrf)
    assert repeat_self.status_code == 401, repeat_self.text
    typed = repeat_self.json()["error"]
    assert typed["code"] == "AUTH_REQUIRED", "撤己当前后重 DELETE 分型必须是 AUTH_REQUIRED"
    assert typed["message"] == "会话无效或已过期"
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 401, me.text
    assert me.json()["error"]["code"] == "AUTH_REQUIRED"
