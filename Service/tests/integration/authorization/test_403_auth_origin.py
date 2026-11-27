"""403 负向覆盖：会话前 O 面端点的跨站 Origin 门（auth / password-resets / platform-auth login）。

403 来源都是 handler 第一句的内联守卫：
  `app/modules/identity/api.py:302/484/506`、`app/modules/identity/platform_api.py:65`
  `if not same_origin(request): raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)`
四类来源里属 `origin`：负向是「同源之外的 Origin」（此处用 `https://evil.example`），
反证是「同源 Origin + 合法请求体」拿到业务成功码（200 / 202）。

注：本文件的 403 断言同时校验 `message == "Origin 校验失败"`——
**此处依赖用户可见文案，改文案时同步改这里**
（另两种 403 文案是 "权限不足" 与 "CSRF 校验失败"）。
"""

import pytest
from sqlalchemy import text

from app.modules.identity.security import hash_password
from app.modules.identity.services.platform_admin import create_platform_admin

ORIGIN = {"Origin": "http://testserver"}
CROSS_SITE = {"Origin": "https://evil.example"}
PASSWORD = "correct-password-123"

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


def _active_member(make_tenant, make_user, make_membership) -> tuple[dict, dict]:
    tenant = make_tenant()
    user = make_user(password_hash=hash_password(PASSWORD))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="origin-probe",
        display_name="origin-probe",
        status="active",
    )
    return tenant, member


def test_tenant_login_forbidden_from_cross_site_origin(
    client, make_tenant, make_user, make_membership
):
    tenant, member = _active_member(make_tenant, make_user, make_membership)
    body = {
        "tenant_code": tenant["code"],
        "username": member["login_name"],
        "password": PASSWORD,
    }
    denied = client.post("/api/v1/auth/login", json=body, headers=CROSS_SITE)
    _assert_origin_denied(denied)

    # 成对证据（会话前流程）：同源 + 错误凭据 → 401，不是 403；所以 403 只能来自 Origin 门
    wrong = client.post(
        "/api/v1/auth/login",
        json={**body, "password": "definitely-wrong-password"},
        headers=ORIGIN,
    )
    assert wrong.status_code == 401, wrong.text
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS", wrong.text

    allowed = client.post("/api/v1/auth/login", json=body, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert client.cookies.get("wa_session")


def test_password_reset_forbidden_from_cross_site_origin(
    client, make_tenant, make_user, make_membership
):
    tenant, member = _active_member(make_tenant, make_user, make_membership)
    body = {"tenant_code": tenant["code"], "email": "someone@synth.cn"}
    denied = client.post("/api/v1/auth/password-resets", json=body, headers=CROSS_SITE)
    _assert_origin_denied(denied)

    # 本端点按防枚举设计恒回 202（无 401 分支），
    # 所以配对证据是「同源 → 202」而非「同源缺凭据 → 401」
    allowed = client.post("/api/v1/auth/password-resets", json=body, headers=ORIGIN)
    assert allowed.status_code == 202, allowed.text
    assert allowed.json()["data"] == {"received": True}
    assert member["id"]


def test_platform_login_forbidden_from_cross_site_origin(client, seeded_platform_admin_role):
    create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")
    body = {"email": "ops@synth.cn", "password": "Passw0rd!123"}
    denied = client.post("/api/v1/platform-auth/login", json=body, headers=CROSS_SITE)
    _assert_origin_denied(denied)

    wrong = client.post(
        "/api/v1/platform-auth/login",
        json={**body, "password": "definitely-wrong-password"},
        headers=ORIGIN,
    )
    assert wrong.status_code == 401, wrong.text
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS", wrong.text

    allowed = client.post("/api/v1/platform-auth/login", json=body, headers=ORIGIN)
    assert allowed.status_code == 202, allowed.text
    data = allowed.json()["data"]
    assert data["challenge_kind"] == "enrollment"
    assert "wa_platform_session" not in allowed.cookies
