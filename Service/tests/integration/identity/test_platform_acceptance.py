"""AC01.01 P 子范围 + AC01.02 平台挑战隔离验收矩阵。

AC01.01：空租户库（tenants=0）下平台管理员全闭环——bootstrap → platform enrollment
绑定 → 登录 202 → MFA verify 200+独立 Cookie → me/csrf → logout 204 → 旧凭据 401，
并断言 platform_admin 种子角色的 5 项平台权限随会话下发。
AC01.02：audience 双向不可互换的干净证明——两方向挑战的 purpose 都固定为 login，
唯一变量是 audience（tenant↔platform），互换使用一律 409，且拒绝不消费挑战。
"""

import time
import uuid
from urllib.parse import parse_qs, urlparse

import pyotp
import pytest
from sqlalchemy import text

from app.modules.identity.security import hash_password, token_hash
from app.modules.identity.services.platform_admin import create_platform_admin

# 与 rev1 迁移种子一致的 platform_admin 角色/权限：clean_tables 连种子一并清掉后按同款重建
_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
)
_ORIGIN = {"Origin": "http://testserver"}
_TOTP_PERIOD = 30


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """platform_admin 角色连同 5 项权限授予按迁移同款重建（验收要断言权限下发）。"""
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


def _current_window() -> int:
    return int(time.time() // _TOTP_PERIOD)


def _totp_now(secret: str) -> str:
    """在 30s 窗的安全区取码：totp_verify 是 valid_window=0（零漂移容忍），
    取码与校验分处相邻窗会直接判失败；避开窗边界给 HTTP 往返留 ≥3s 余量。
    （pyotp verify 无跨挑战重放台账，同窗同码不会被判重放——取码只需避边界。）"""
    while not 3 <= time.time() % _TOTP_PERIOD <= 26:
        time.sleep(0.2)
    return pyotp.TOTP(secret).now()


def _totp_after_window(secret: str, used_window: int) -> str:
    """等跨入 used_window 之后的下一个 30s 窗再取码。confirm 与 verify 用同一
    TOTP secret，相邻同窗取码会得到相同 6 位码：当前实现虽无重放台账、同码可通过，
    但错开窗口既满足“相邻取码不同窗”的验收前提，也彻底消除跨窗边界抖动。"""
    while _current_window() <= used_window:
        time.sleep(0.5)
    return _totp_now(secret)


def _secret_from(otpauth_uri: str) -> str:
    return parse_qs(urlparse(otpauth_uri).query)["secret"][0]


def _bind_platform_mfa(client, enrollment_challenge_id: str) -> tuple[str, int]:
    """platform enrollment start+confirm（audience=platform 由路由给出），
    返回 (totp secret, confirm 取码所在窗)。"""
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_challenge_id},
        headers=_ORIGIN,
    )
    assert started.status_code == 201
    secret = _secret_from(started.json()["data"]["otpauth_uri"])
    code = _totp_now(secret)
    confirm_window = _current_window()
    confirmed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{enrollment_challenge_id}/confirm",
        json={"code": code},
        headers=_ORIGIN,
    )
    assert confirmed.status_code == 204
    return secret, confirm_window


def _seed_tenant_admin(db_engine, tenant, user) -> None:
    """tenant 管理员主体（members.update ∈ ADMIN_PERMISSIONS，登录才走 MFA 挑战）。"""
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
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
            {"tenant": tenant["id"], "member": member_id, "user": user["id"], "now": now},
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


def test_ac0101_platform_full_flow_without_any_tenant(
    client, seeded_platform_admin_role, db_engine
):
    # AC01.01 P 子范围：库里一个租户都没有（tenants=0）时平台管理员仍走完整闭环
    with db_engine.begin() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM tenants")).scalar_one() == 0

    admin = create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")
    assert admin["enrollment_challenge_id"]
    assert admin["platform_member_id"]

    secret, confirm_window = _bind_platform_mfa(client, admin["enrollment_challenge_id"])

    login = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "OPS@synth.cn", "password": "Passw0rd!123"},
        headers=_ORIGIN,
    )
    assert login.status_code == 202
    login_data = login.json()["data"]
    # SM01：P 恒返挑战、绝不直发会话；已绑 MFA → login 挑战
    assert login_data["challenge_kind"] == "mfa"
    challenge_id = login_data["challenge_id"]
    assert challenge_id

    code = _totp_after_window(secret, confirm_window)
    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": code},
        headers=_ORIGIN,
    )
    assert verified.status_code == 200
    # 独立 P Cookie 下发（与 M 的 wa_session 分表分名）
    assert "wa_platform_session" in verified.cookies
    data = verified.json()["data"]
    assert data["platform_member_id"] == admin["platform_member_id"]
    # platform_admin 种子角色的 5 项平台权限随会话下发（契约 §2 PlatformSessionView）
    assert set(_BOOTSTRAP_PERMISSIONS) <= set(data["permissions"])

    assert client.get("/api/v1/platform-auth/me").status_code == 200
    csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    assert csrf
    old_token = client.cookies.get("wa_platform_session")
    assert old_token

    out = client.post(
        "/api/v1/platform-auth/logout",
        headers={**_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert out.status_code == 204
    assert client.get("/api/v1/platform-auth/me").status_code == 401

    # 旧凭据服务端已吊销：手动塞回原 token 也换不回会话（不只是 Cookie 被删）
    client.cookies.set("wa_platform_session", old_token)
    assert client.get("/api/v1/platform-auth/me").status_code == 401


def test_ac0102_audiences_never_interchange(
    client, seeded_platform_admin_role, db_engine, make_tenant, make_user
):
    # AC01.02 平台挑战隔离：两方向挑战 purpose 都固定为 login，唯一变量是 audience。
    # 上一轮评审指出正向用例混杂了 purpose——本例先各自经真实登录拿到 purpose=login
    # 挑战，再互换使用，隔离掉 purpose 变量。

    # ---- 方向 1：tenant 侧 purpose=login 挑战 ----
    tenant = make_tenant()
    user = make_user(password_hash=hash_password("correct-password-123"))
    _seed_tenant_admin(db_engine, tenant, user)

    # tenant 管理员先经 enrollment 闭环绑定 MFA（audience=tenant），登录才会发 login 挑战
    first_login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers=_ORIGIN,
    )
    assert first_login.status_code == 202
    enrollment_id = first_login.json()["data"]["enrollment_challenge_id"]
    started = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers=_ORIGIN,
    )
    assert started.status_code == 201
    tenant_secret = _secret_from(started.json()["data"]["otpauth_uri"])
    confirmed = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": _totp_now(tenant_secret)},
        headers=_ORIGIN,
    )
    assert confirmed.status_code == 204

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
    assert tenant_login.json()["data"]["challenge_kind"] == "mfa"
    tenant_login_challenge = tenant_login.json()["data"]["challenge_id"]
    assert tenant_login_challenge

    # ---- 方向 2：platform 侧 purpose=login 挑战 ----
    admin = create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")
    _bind_platform_mfa(client, admin["enrollment_challenge_id"])
    platform_login = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "ops@synth.cn", "password": "Passw0rd!123"},
        headers=_ORIGIN,
    )
    assert platform_login.status_code == 202
    assert platform_login.json()["data"]["challenge_kind"] == "mfa"
    platform_login_challenge = platform_login.json()["data"]["challenge_id"]
    assert platform_login_challenge

    # 隔离前提：库里两条挑战 purpose 同为 login、状态同为 pending，只有 audience 不同
    def _challenge_rows():
        with db_engine.begin() as conn:
            return conn.execute(
                text(
                    "SELECT audience, purpose, status FROM auth_challenges "
                    "WHERE challenge_hash IN (:t, :p)"
                ),
                {
                    "t": token_hash(tenant_login_challenge),
                    "p": token_hash(platform_login_challenge),
                },
            ).fetchall()

    assert {(row[0], row[1], row[2]) for row in _challenge_rows()} == {
        ("tenant", "login", "pending"),
        ("platform", "login", "pending"),
    }

    # tenant 的 login 挑战用于 platform mfa/verify → 409（audience 不匹配，purpose 相同也拒绝）
    cross_to_platform = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": tenant_login_challenge, "code": "123456"},
        headers=_ORIGIN,
    )
    assert cross_to_platform.status_code == 409
    assert cross_to_platform.json()["error"]["code"] == "CHALLENGE_EXPIRED"

    # 反向：platform 的 login 挑战用于 tenant mfa/verify → 409
    cross_to_tenant = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": platform_login_challenge, "code": "123456"},
        headers=_ORIGIN,
    )
    assert cross_to_tenant.status_code == 409
    assert cross_to_tenant.json()["error"]["code"] == "CHALLENGE_EXPIRED"

    # 跨 audience 拒绝是“不存在/过期”语义，不动行状态：两条挑战仍 pending 可各自继续用
    assert {(row[0], row[1], row[2]) for row in _challenge_rows()} == {
        ("tenant", "login", "pending"),
        ("platform", "login", "pending"),
    }
