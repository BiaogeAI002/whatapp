"""P 面路由：独立 Cookie、必 MFA、M Cookie 不被接受、CSRF/Origin 守卫、audience 隔离。"""

import uuid
from urllib.parse import parse_qs, urlparse

import pyotp
import pytest
from sqlalchemy import text

from app.modules.identity.security import hash_password
from app.modules.identity.services.platform_admin import create_platform_admin

# 与 rev1 迁移种子一致的 platform_admin 角色/权限 ID：clean_tables 清种子后按同款重建
_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
)
_ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """clean_tables 连迁移种子一并清空：platform_admin 角色与其权限授予按迁移同款重建。"""
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " 'platform_admin', '平台管理员', 1)"
            ),
            {"id": _BOOTSTRAP_ROLE_ID},
        )
        for permission_code in _BOOTSTRAP_PERMISSIONS:
            conn.execute(
                text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": _BOOTSTRAP_ROLE_ID, "code": permission_code},
            )
    return _BOOTSTRAP_ROLE_ID


def _login(client, email: str, password: str):
    return client.post(
        "/api/v1/platform-auth/login",
        json={"email": email, "password": password},
        headers=_ORIGIN,
    )


def _bootstrap_bound_admin(
    client, *, email: str = "ops@synth.cn", password: str = "Passw0rd!123"
) -> tuple[str, str, str]:
    """初始化平台管理员并经 enrollments 端点完成首次 MFA 绑定，返回 (secret, email, password)。"""
    result = create_platform_admin(email, "运维管理员", password)
    enrollment_challenge = result["enrollment_challenge_id"]
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_challenge},
        headers=_ORIGIN,
    )
    assert started.status_code == 201
    secret = parse_qs(urlparse(started.json()["data"]["otpauth_uri"]).query)["secret"][0]
    confirmed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{enrollment_challenge}/confirm",
        json={"code": pyotp.TOTP(secret).now()},
        headers=_ORIGIN,
    )
    assert confirmed.status_code == 204
    return secret, email, password


def _mfa_challenge(client, email: str, password: str) -> str:
    r = _login(client, email, password)
    assert r.status_code == 202
    data = r.json()["data"]
    assert data["challenge_kind"] == "mfa"
    return data["challenge_id"]


def test_platform_login_returns_202_challenge(client, seeded_platform_admin_role):
    # 已初始化但未绑 MFA 的平台管理员：P 恒走挑战，不直接发会话（SM01）
    create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")

    r = _login(client, "OPS@synth.cn", "Passw0rd!123")

    assert r.status_code == 202
    assert r.headers["cache-control"] == "no-store"
    data = r.json()["data"]
    assert data["challenge_kind"] == "enrollment"
    assert data["enrollment_challenge_id"]
    assert data["expires_at"]
    # 未绑 MFA 不发放登录 challenge，更不发放会话 Cookie
    assert data["challenge_id"] is None
    assert "wa_platform_session" not in r.cookies


def test_platform_endpoints_reject_tenant_cookie(client):
    # M Cookie 不能换取 P 会话（DEC11/SM01）：P 端点只读独立 Cookie，不认 wa_session
    client.cookies.set("wa_session", "any-value")

    me = client.get("/api/v1/platform-auth/me")
    csrf = client.get("/api/v1/platform-auth/csrf")
    logout = client.post("/api/v1/platform-auth/logout")

    for response in (me, csrf, logout):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_platform_verify_rejects_tenant_challenge(
    client, db_engine, make_tenant, make_user
):
    # tenant 登录得到的 challenge 用于 platform mfa/verify：audience 不可互换 → 409
    tenant = make_tenant()
    user = make_user(password_hash=hash_password("correct-password-123"))
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    now = user["created_at"]
    # 管理员权限（members.update ∈ ADMIN_PERMISSIONS）才会签发 tenant 登录挑战
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,"
                "authz_version) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),'mira','Mira','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "user": user["id"],
                "now": now,
            },
        )
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),:now,:now,1,"
                "'Admin',1)"
            ),
            {"tenant": tenant["id"], "role": role_id, "now": now},
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions "
                "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:role,'-','')),'members.update')"
            ),
            {"tenant": tenant["id"], "id": str(uuid.uuid4()), "role": role_id, "now": now},
        )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant["id"],
                "id": str(uuid.uuid4()),
                "member": member_id,
                "role": role_id,
                "now": now,
            },
        )
    tenant_login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers=_ORIGIN,
    )
    assert tenant_login.status_code == 202
    tenant_challenge = tenant_login.json()["data"]["enrollment_challenge_id"]

    r = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": tenant_challenge, "code": "123456"},
        headers=_ORIGIN,
    )

    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CHALLENGE_EXPIRED"


def test_tenant_enrollments_reject_platform_challenge(
    client, seeded_platform_admin_role
):
    # 反向隔离：platform enrollment challenge 不能在 tenant 绑定端点使用
    result = create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")

    r = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": result["enrollment_challenge_id"]},
        headers=_ORIGIN,
    )

    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CHALLENGE_EXPIRED"


def test_platform_logout_requires_csrf_and_origin(
    client, seeded_platform_admin_role, db_engine
):
    secret, email, password = _bootstrap_bound_admin(client)
    challenge_id = _mfa_challenge(client, email, password)
    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": pyotp.TOTP(secret).now()},
        headers=_ORIGIN,
    )
    assert verified.status_code == 200
    # PlatformSessionView 字段白名单：无 tenant_code/membership 身份字段，无 secret
    assert set(verified.json()["data"]) == {
        "platform_member_id",
        "display_name",
        "permissions",
        "authz_version",
        "expires_at",
    }
    assert "platform.tenant.read" in verified.json()["data"]["permissions"]
    csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]

    missing_origin = client.post(
        "/api/v1/platform-auth/logout", headers={"X-CSRF-Token": csrf}
    )
    missing_csrf = client.post("/api/v1/platform-auth/logout", headers=_ORIGIN)
    wrong_csrf = client.post(
        "/api/v1/platform-auth/logout",
        headers={**_ORIGIN, "X-CSRF-Token": "0" * 32},
    )
    assert missing_origin.status_code == 403
    assert missing_csrf.status_code == 403
    assert wrong_csrf.status_code == 403
    # 守卫拒绝不得误杀会话：凭据仍有效
    assert client.get("/api/v1/platform-auth/me").status_code == 200

    out = client.post(
        "/api/v1/platform-auth/logout",
        headers={**_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert out.status_code == 204
    # 退出后旧凭据失效
    assert client.get("/api/v1/platform-auth/me").status_code == 401
    replay = client.post(
        "/api/v1/platform-auth/logout",
        headers={**_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert replay.status_code == 401


def test_platform_full_flow_enroll_login_verify_me(
    client, seeded_platform_admin_role, db_engine
):
    secret, email, password = _bootstrap_bound_admin(client)
    challenge_id = _mfa_challenge(client, email, password)

    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": pyotp.TOTP(secret).now()},
        headers=_ORIGIN,
    )
    assert verified.status_code == 200
    assert verified.headers["cache-control"] == "no-store"
    assert "wa_platform_session" in verified.cookies
    data = verified.json()["data"]
    assert data["platform_member_id"]
    assert "_session_id" not in data
    # 平台视角不回租户字段
    assert "tenant_code" not in data and "membership_id" not in data

    me = client.get("/api/v1/platform-auth/me")
    assert me.status_code == 200
    assert me.json()["data"]["platform_member_id"] == data["platform_member_id"]
    assert me.headers["cache-control"] == "no-store"

    csrf = client.get("/api/v1/platform-auth/csrf")
    assert csrf.status_code == 200
    assert csrf.json()["data"]["token"]

    # 挑战单次消费：同一 challenge 重放 → 409
    replay = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": pyotp.TOTP(secret).now()},
        headers=_ORIGIN,
    )
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "CHALLENGE_CONSUMED"


def test_platform_login_rejects_captcha_until_dec13(
    client, seeded_platform_admin_role
):
    # DEC13 未批准：captcha 字段保留进 schema，但入口一律 400 拒绝（与 tenant 现行一致）
    r = client.post(
        "/api/v1/platform-auth/login",
        json={
            "email": "ops@synth.cn",
            "password": "Passw0rd!123",
            "captcha": {"id": str(uuid.uuid4()), "answer": "AB12CD"},
        },
        headers=_ORIGIN,
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "INVALID_REQUEST"


def test_platform_login_throttles_after_five_failures(client, db_engine, clean_tables):
    # 节流对 platform 生效：账号不存在同样计数，第 6 次 429 + Retry-After
    body = {"email": "ghost@synth.cn", "password": "x" * 8}
    for _ in range(5):
        r = client.post("/api/v1/platform-auth/login", json=body, headers=_ORIGIN)
        assert r.status_code == 401

    sixth = client.post("/api/v1/platform-auth/login", json=body, headers=_ORIGIN)

    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "RATE_LIMITED"
    assert int(sixth.headers["retry-after"]) > 0


def test_platform_enrollments_start_rejects_bound_account_change(
    client, seeded_platform_admin_role
):
    # 已绑定 MFA 的再验证/改绑不在本任务范围：STATE_CONFLICT（与 tenant 同口径）
    r = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"challenge_id": str(uuid.uuid4())},
        headers=_ORIGIN,
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "STATE_CONFLICT"


async def test_platform_routes_reject_cross_site_origin_before_database_access():
    import httpx

    from app.core.config import Settings
    from app.main import create_app

    transport = httpx.ASGITransport(app=create_app(Settings(app_env="test")))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        login = await client.post(
            "/api/v1/platform-auth/login",
            json={"email": "ops@synth.cn", "password": "whatever"},
            headers={"Origin": "https://attacker.invalid"},
        )
        enrollment = await client.post(
            "/api/v1/platform-auth/mfa/enrollments",
            json={"enrollment_challenge_id": str(uuid.uuid4())},
            headers={"Origin": "https://attacker.invalid"},
        )

    assert login.status_code == 403
    assert login.json()["error"]["code"] == "FORBIDDEN"
    assert enrollment.status_code == 403
    assert enrollment.json()["error"]["code"] == "FORBIDDEN"


def test_platform_me_rejects_real_tenant_session_token(
    client, db_engine, make_tenant, make_user
):
    # 真实 M token 塞进 P Cookie 名下也是 401：M/P 会话分表按 token_hash 查找天然互不命中；
    # 钉住防将来合并会话表后，同一条查询把 M token 认领成 P 会话
    tenant = make_tenant()
    user = make_user(password_hash=hash_password("correct-password-123"))
    now = user["created_at"]
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,"
                "authz_version) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),'mira','Mira','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": str(uuid.uuid4()),
                "user": user["id"],
                "now": now,
            },
        )
    # 非管理员 tenant 登录直接发 M 会话（不走 MFA 挑战）
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers=_ORIGIN,
    )
    assert login.status_code == 200
    m_token = login.cookies["wa_session"]
    assert m_token

    client.cookies.set("wa_platform_session", m_token)
    me = client.get("/api/v1/platform-auth/me")
    csrf = client.get("/api/v1/platform-auth/csrf")

    for response in (me, csrf):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_login_routes_declare_retry_after_on_429():
    # 429 RATE_LIMITED 必须回 Retry-After（API-CONTRACT §1）：OpenAPI 响应头声明与运行时一致
    from app.core.config import Settings
    from app.main import create_app

    schema = create_app(Settings(app_env="test")).openapi()
    for path in ("/api/v1/auth/login", "/api/v1/platform-auth/login"):
        retry_after = schema["paths"][path]["post"]["responses"]["429"]["headers"][
            "Retry-After"
        ]
        assert retry_after["schema"]["type"] == "integer"
        assert retry_after["description"]
