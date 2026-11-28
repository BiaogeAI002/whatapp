"""401 负向：MFA 两个 confirm 与 tenant verify 的「错误 TOTP」分支。

覆盖 v9 判据扩出的三个 401 缺口（`/auth/mfa/enrollments/{id}/confirm`、
`/auth/mfa/verify`、`/platform-auth/mfa/enrollments/{id}/confirm`）：

    identity/services/enrollment.py:112
        if not sec.totp_verify(pending_secret, code):
            ... raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
    identity/services/authentication.py:297
        if not sec.totp_verify(secret, code):
            ... raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)

这三个端点都是会话前（O）流程：没有会话可带，401 不是「缺 cookie」，而是
**挑战已进入下一步、但 TOTP 错误**。所以负向必须先构造真挑战（真登录 → 真 201/202 挑战），
不能靠裸调一个不存在的 challenge（那会落 404/409，证不到这道门）。

写法约束：每个负向配一条同流程正控（正确 TOTP → 204/200），证明 401 来自校验分支
而不是流程/身份/路由；正控在 confirm 之后必须能继续走登录流程（不被 401 顶掉）。
"""

import uuid

import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity.security import hash_password
from app.modules.identity.services.platform_admin import create_platform_admin

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "correct-password-123"
PLATFORM_PASSWORD = "Passw0rd!123"

_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
)


def _wrong_code(secret: str) -> str:
    """与当前窗口不同的 6 位码；totp_verify 是 valid_window=0，换码必失败。"""
    valid = _totp_now(secret)
    return "000000" if valid != "000000" else "111111"


def _seed_admin_member(db_engine, make_tenant, make_user):
    """本租户管理员（含管理员权限码 → 首次登录强制 MFA enrollment）。"""
    tenant = make_tenant()
    user = make_user(password_hash=hash_password(PASSWORD))
    member_id = str(uuid.uuid4())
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
                "member": member_id,
                "user": user["id"],
                "now": now,
            },
        )
        role_id = str(uuid.uuid4())
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),:now,:now,"
                "1,'Admin',1)"
            ),
            {"tenant": tenant["id"], "role": role_id, "now": now},
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions "
                "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:role,'-','')),:permission)"
            ),
            [
                {
                    "tenant": tenant["id"],
                    "id": str(uuid.uuid4()),
                    "role": role_id,
                    "now": now,
                    "permission": permission,
                }
                for permission in ("members.update", "tenant.read", "domains.read")
            ],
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
    return tenant, user


def _tenant_login(client, tenant):
    return client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )


def _start_tenant_enrollment(client, enrollment_challenge_id: str):
    return client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_challenge_id},
        headers=ORIGIN,
    )


def _secret_of(response) -> str:
    from urllib.parse import parse_qs, urlparse

    return parse_qs(urlparse(response.json()["data"]["otpauth_uri"]).query)["secret"][0]


def _bind_tenant_mfa(client, tenant) -> str:
    """完成一次真实 enrollment，返回 TOTP 密钥（供 verify 用例复用）。"""
    login = _tenant_login(client, tenant)
    assert login.status_code == 202, login.text
    enrollment_challenge_id = login.json()["data"]["enrollment_challenge_id"]
    started = _start_tenant_enrollment(client, enrollment_challenge_id)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)
    confirmed = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_challenge_id}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert confirmed.status_code == 204, confirmed.text
    return secret


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """clean_tables 连迁移种子一并清空：按迁移同款重建平台角色与权限。"""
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
        for code in _BOOTSTRAP_PERMISSIONS:
            conn.execute(
                text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": _BOOTSTRAP_ROLE_ID, "code": code},
            )
    return _BOOTSTRAP_ROLE_ID


def test_tenant_confirm_wrong_code_is_401(client, db_engine, make_tenant, make_user):
    tenant, _user = _seed_admin_member(db_engine, make_tenant, make_user)
    login = _tenant_login(client, tenant)
    assert login.status_code == 202, login.text
    enrollment_challenge_id = login.json()["data"]["enrollment_challenge_id"]
    started = _start_tenant_enrollment(client, enrollment_challenge_id)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)

    response = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_challenge_id}/confirm",
        json={"code": _wrong_code(secret)},
        headers=ORIGIN,
    )

    assert response.status_code == 401, response.text
    payload = response.json()
    assert payload["error"]["code"] == "MFA_CODE_INVALID", payload
    assert payload["error"]["message"] == "验证码不正确", payload
    assert "data" not in payload, payload


def test_tenant_confirm_correct_code_is_204_positive_control(
    client, db_engine, make_tenant, make_user
):
    tenant, _user = _seed_admin_member(db_engine, make_tenant, make_user)
    login = _tenant_login(client, tenant)
    assert login.status_code == 202, login.text
    enrollment_challenge_id = login.json()["data"]["enrollment_challenge_id"]
    started = _start_tenant_enrollment(client, enrollment_challenge_id)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)

    response = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_challenge_id}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )

    assert response.status_code == 204, response.text
    # 绑定成功后再登录必须进入 verify 挑战：证明 204 的流程没被 401 顶掉
    again = _tenant_login(client, tenant)
    assert again.status_code == 202, again.text
    assert again.json()["data"]["challenge_kind"] == "mfa", again.json()


def test_tenant_verify_wrong_code_is_401(client, db_engine, make_tenant, make_user):
    tenant, _user = _seed_admin_member(db_engine, make_tenant, make_user)
    secret = _bind_tenant_mfa(client, tenant)
    login = _tenant_login(client, tenant)
    assert login.status_code == 202, login.text
    challenge_id = login.json()["data"]["challenge_id"]

    response = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": _wrong_code(secret)},
        headers=ORIGIN,
    )

    assert response.status_code == 401, response.text
    payload = response.json()
    assert payload["error"]["code"] == "MFA_CODE_INVALID", payload
    assert payload["error"]["message"] == "验证码不正确", payload
    assert client.get("/api/v1/auth/me").status_code == 401


def test_tenant_verify_correct_code_is_200_positive_control(
    client, db_engine, make_tenant, make_user
):
    tenant, _user = _seed_admin_member(db_engine, make_tenant, make_user)
    secret = _bind_tenant_mfa(client, tenant)
    login = _tenant_login(client, tenant)
    assert login.status_code == 202, login.text
    challenge_id = login.json()["data"]["challenge_id"]

    response = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": _totp_now(secret)},
        headers=ORIGIN,
    )

    assert response.status_code == 200, response.text
    assert client.get("/api/v1/auth/me").status_code == 200


def test_platform_confirm_wrong_code_is_401(client, seeded_platform_admin_role):
    admin = create_platform_admin("ops@synth.cn", "运维管理员", PLATFORM_PASSWORD)
    enrollment_challenge_id = admin["enrollment_challenge_id"]
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_challenge_id},
        headers=ORIGIN,
    )
    assert started.status_code == 201, started.text
    secret = _secret_of(started)

    response = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{enrollment_challenge_id}/confirm",
        json={"code": _wrong_code(secret)},
        headers=ORIGIN,
    )

    assert response.status_code == 401, response.text
    payload = response.json()
    assert payload["error"]["code"] == "MFA_CODE_INVALID", payload
    assert payload["error"]["message"] == "验证码不正确", payload
    assert "data" not in payload, payload


def test_platform_confirm_correct_code_is_204_positive_control(
    client, seeded_platform_admin_role
):
    admin = create_platform_admin("ops@synth.cn", "运维管理员", PLATFORM_PASSWORD)
    enrollment_challenge_id = admin["enrollment_challenge_id"]
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_challenge_id},
        headers=ORIGIN,
    )
    assert started.status_code == 201, started.text
    secret = _secret_of(started)

    response = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{enrollment_challenge_id}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )

    assert response.status_code == 204, response.text
