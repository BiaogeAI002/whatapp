"""422 负向覆盖：平台面两格 + M 面支持待办一格（VALIDATION_FAILED）。

    GET /platform-audit-logs        ?limit=101   audit_logs/platform_api.py:37-42（P 面 le=100）
    GET /platform-runtime-logs      ?limit=201   runtime_logs/api.py:24-30（P 面 le=200）
    GET /support-access-requests    ?limit=101   identity/api.py:1191-1194（M 面 le=100）

三格的 422 都发生在进入 handler 之前（FastAPI 请求校验）：

  · `P_SESSION` / `M_SESSION` 都是 `APIKeyCookie(auto_error=False)`，本身不抛 401；
    401 来自 handler 内的 `_actor`，排在请求校验之后。
  · 权限门在 handler 体内：`platform.audit.read`（platform_api.py:45）、
    `platform.runtime_logs.read`（runtime_logs/api.py:33）、
    `support.requests.read`（identity/api.py:1197）。
  · 三个 GET 只读，不校验 CSRF。

actor 按端点自己的权限面构造：

  · 平台审计：`seeded_platform_admin_role` 种出 platform_admin 角色（含
    platform.audit.read），`_p_login` 走 enroll → confirm → login 202 → MFA verify。
  · 平台运行日志：`_BOOTSTRAP_PERMISSIONS` 里**没有** platform.runtime_logs.read，
    所以本用例用 `_seed_platform_role` 另建一个只持该码的平台角色再登录。
  · 支持待办：M 面同租户成员持 `support.requests.read`（不在 ADMIN_PERMISSIONS，
    登录 200 直发会话，不走 MFA）。

正向对照：同 op 把 limit 换成合法值 1 → 200，证明 422 来自参数而不是会话/权限。
"""

import uuid

from app.modules.identity import security as sec
from tests.integration.identity.test_404_roles import _seed_role
from tests.integration.identity.test_platform_tenants import (
    _p_login,
    _seed_platform_role,
)

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "Passw0rd!123"
_M_PASSWORD = "plat422-password-123"


def _assert_validation(response, field: str = "limit") -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _login_m_actor(
    client, db_engine, make_tenant, make_user, make_membership, codes: tuple[str, ...]
) -> dict:
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(_M_PASSWORD))
    login_name = f"plat422-{uuid.uuid4().hex[:8]}"
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
    )
    _seed_role(
        db_engine,
        tenant["id"],
        name=f"role-{login_name}",
        codes=codes,
        member_id=member["id"],
    )
    client.cookies.clear()
    granted = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": _M_PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert granted.status_code == 200, granted.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return {**member, "tenant": tenant, "login_name": login_name, "csrf": csrf}


def test_platform_audit_logs_rejects_out_of_range_limit(
    client, seeded_platform_admin_role
):
    _p_login(client, "audit422@synth.cn", _PASSWORD)

    denied = client.get(
        "/api/v1/platform-audit-logs", params={"limit": 101}, headers=_ORIGIN
    )
    _assert_validation(denied)

    allowed = client.get(
        "/api/v1/platform-audit-logs", params={"limit": 1}, headers=_ORIGIN
    )
    assert allowed.status_code == 200, allowed.text


def test_platform_runtime_logs_rejects_out_of_range_limit(client, db_engine):
    _seed_platform_role(db_engine, "runtime_reader", ("platform.runtime_logs.read",))
    _p_login(client, "runtime422@synth.cn", _PASSWORD, role_code="runtime_reader")

    denied = client.get(
        "/api/v1/platform-runtime-logs", params={"limit": 201}, headers=_ORIGIN
    )
    _assert_validation(denied)

    allowed = client.get(
        "/api/v1/platform-runtime-logs", params={"limit": 1}, headers=_ORIGIN
    )
    assert allowed.status_code == 200, allowed.text


def test_support_access_requests_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, make_membership
):
    _login_m_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        codes=("support.requests.read",),
    )

    denied = client.get(
        "/api/v1/support-access-requests", params={"limit": 101}, headers=_ORIGIN
    )
    _assert_validation(denied)

    allowed = client.get(
        "/api/v1/support-access-requests", params={"limit": 1}, headers=_ORIGIN
    )
    assert allowed.status_code == 200, allowed.text
