"""403 负向覆盖：tenant MFA 三格（enrollments / confirm / verify）跨站 Origin 门。

403 来源都是 handler 第一句内联守卫（`app/modules/identity/api.py:436/463/302`）：
`if not same_origin(request): raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)`
属 `origin`：负向用跨站 Origin，反证走真流程
（enrollment 201 → confirm 204 → login 挑战 → verify 200）。

这三格是**会话前流程**：调用时没有会话，因此没有“同源缺凭据 → 401”这一半；
反证就是“同源 + 合法挑战/验证码”走通业务。注：本文件的 403 断言同时校验
`message == "Origin 校验失败"`——**此处依赖用户可见文案，改文案时同步改这里**。
"""

import base64
import json
import uuid
from urllib.parse import parse_qs, urlparse

from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity.security import hash_password

ORIGIN = {"Origin": "http://testserver"}
CROSS_SITE = {"Origin": "https://evil.example"}
PASSWORD = "correct-password-123"


def _key(value: int = 17) -> str:
    return base64.urlsafe_b64encode(bytes([value]) * 32).decode().rstrip("=")


def _configure_mfa_keys(monkeypatch) -> None:
    monkeypatch.setenv("MFA_ENCRYPTION_KEYS", json.dumps({"test-v1": _key()}))
    monkeypatch.setenv("MFA_ACTIVE_KEY_ID", "test-v1")


def _seed_admin(db_engine, make_tenant, make_user) -> tuple[dict, dict]:
    tenant = make_tenant(status="active")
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
            {"tenant": tenant["id"], "member": member_id, "user": user["id"], "now": now},
        )
        role_id = str(uuid.uuid4())
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:role,'-','')),:now,:now,1,'Admin',1)"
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
                {"tenant": tenant["id"], "id": str(uuid.uuid4()), "role": role_id, "now": now,
                 "permission": code}
                for code in ("members.update", "tenant.read", "domains.read")
            ],
        )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {"tenant": tenant["id"], "id": str(uuid.uuid4()), "member": member_id,
             "role": role_id, "now": now},
        )
    return tenant, user


def _assert_origin_denied(response) -> None:
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    assert error["message"] == "Origin 校验失败", error
    assert error["details"] is None, error


def _login(client, tenant: dict) -> dict:
    return client.post(
        "/api/v1/auth/login",
        json={"tenant_code": tenant["code"], "username": "mira", "password": PASSWORD},
        headers=ORIGIN,
    )


def _enrollment_challenge(client, tenant: dict) -> str:
    login = _login(client, tenant)
    assert login.status_code == 202, login.text
    data = login.json()["data"]
    assert data["challenge_kind"] == "enrollment"
    return data["enrollment_challenge_id"]


def _start_enrollment(client, challenge_id: str, headers: dict) -> dict:
    return client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": challenge_id},
        headers=headers,
    )


def _secret_of(response) -> str:
    return parse_qs(urlparse(response.json()["data"]["otpauth_uri"]).query)["secret"][0]


def test_tenant_enrollment_forbidden_from_cross_site_origin(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _ = _seed_admin(db_engine, make_tenant, make_user)
    challenge_id = _enrollment_challenge(client, tenant)

    denied = _start_enrollment(client, challenge_id, CROSS_SITE)
    _assert_origin_denied(denied)

    allowed = _start_enrollment(client, challenge_id, ORIGIN)
    assert allowed.status_code == 201, allowed.text
    assert _secret_of(allowed)


def test_tenant_enrollment_confirm_forbidden_from_cross_site_origin(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _ = _seed_admin(db_engine, make_tenant, make_user)
    challenge_id = _enrollment_challenge(client, tenant)
    started = _start_enrollment(client, challenge_id, ORIGIN)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)
    body = {"code": _totp_now(secret)}

    denied = client.post(
        f"/api/v1/auth/mfa/enrollments/{challenge_id}/confirm",
        json=body,
        headers=CROSS_SITE,
    )
    _assert_origin_denied(denied)

    allowed = client.post(
        f"/api/v1/auth/mfa/enrollments/{challenge_id}/confirm",
        json=body,
        headers=ORIGIN,
    )
    assert allowed.status_code == 204, allowed.text


def test_tenant_mfa_verify_forbidden_from_cross_site_origin(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _ = _seed_admin(db_engine, make_tenant, make_user)
    challenge_id = _enrollment_challenge(client, tenant)
    started = _start_enrollment(client, challenge_id, ORIGIN)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)
    confirmed = client.post(
        f"/api/v1/auth/mfa/enrollments/{challenge_id}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert confirmed.status_code == 204, confirmed.text

    login = _login(client, tenant)
    assert login.status_code == 202, login.text
    verify_challenge = login.json()["data"]["challenge_id"]
    assert verify_challenge

    denied = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": verify_challenge, "code": _totp_now(secret)},
        headers=CROSS_SITE,
    )
    _assert_origin_denied(denied)

    allowed = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": verify_challenge, "code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text
    assert client.cookies.get("wa_session")
