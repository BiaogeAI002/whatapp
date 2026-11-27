"""403 负向覆盖：platform-auth 的 MFA 三格（enrollments / confirm / verify）跨站 Origin 门。

403 来源都是 handler 第一句内联守卫（`app/modules/identity/platform_api.py:157/186/92`）：
`if not same_origin(request): raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)`
四类里属 `origin`：负向用跨站 Origin，反证用同源 Origin + 真挑战/真 TOTP 拿到业务成功码
（201 / 204 / 200）。这三格是**会话前流程**：没有会话可带，因此没有“同源缺凭据 → 401”这一半，
反证就是“同源 + 合法挑战”走通全流程。

注：本文件的 403 断言同时校验 `message == "Origin 校验失败"`——**此处依赖用户可见文案，改文案时同步改这里**。
"""

import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity.services.platform_admin import create_platform_admin

ORIGIN = {"Origin": "http://testserver"}
CROSS_SITE = {"Origin": "https://evil.example"}
PASSWORD = "Passw0rd!123"

_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
)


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


def _assert_origin_denied(response) -> None:
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    assert error["message"] == "Origin 校验失败", error
    assert error["details"] is None, error


def _new_admin() -> dict:
    return create_platform_admin("ops@synth.cn", "运维管理员", PASSWORD)


def _start_enrollment(client, challenge_id: str, headers: dict) -> dict:
    return client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": challenge_id},
        headers=headers,
    )


def _secret_of(response) -> str:
    return parse_qs(urlparse(response.json()["data"]["otpauth_uri"]).query)["secret"][0]


def _bound_admin(client) -> str:
    admin = _new_admin()
    started = _start_enrollment(client, admin["enrollment_challenge_id"], ORIGIN)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)
    confirmed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{admin['enrollment_challenge_id']}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert confirmed.status_code == 204, confirmed.text
    return secret


def test_platform_enrollment_forbidden_from_cross_site_origin(
    client, seeded_platform_admin_role
):
    admin = _new_admin()
    denied = _start_enrollment(client, admin["enrollment_challenge_id"], CROSS_SITE)
    _assert_origin_denied(denied)

    allowed = _start_enrollment(client, admin["enrollment_challenge_id"], ORIGIN)
    assert allowed.status_code == 201, allowed.text
    assert _secret_of(allowed)


def test_platform_enrollment_confirm_forbidden_from_cross_site_origin(
    client, seeded_platform_admin_role
):
    admin = _new_admin()
    started = _start_enrollment(client, admin["enrollment_challenge_id"], ORIGIN)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)
    body = {"code": _totp_now(secret)}

    denied = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{admin['enrollment_challenge_id']}/confirm",
        json=body,
        headers=CROSS_SITE,
    )
    _assert_origin_denied(denied)

    allowed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{admin['enrollment_challenge_id']}/confirm",
        json=body,
        headers=ORIGIN,
    )
    assert allowed.status_code == 204, allowed.text


def test_platform_mfa_verify_forbidden_from_cross_site_origin(
    client, seeded_platform_admin_role
):
    secret = _bound_admin(client)
    login = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "ops@synth.cn", "password": PASSWORD},
        headers=ORIGIN,
    )
    assert login.status_code == 202, login.text
    challenge_id = login.json()["data"]["challenge_id"]
    assert challenge_id

    denied = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": _totp_now(secret)},
        headers=CROSS_SITE,
    )
    _assert_origin_denied(denied)

    allowed = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text
    assert "wa_platform_session" in allowed.cookies
