"""403 权限不足必拒：平台租户管理五格（perm 单来源）。

403 出处：`app/modules/identity/platform_tenants_api.py` 的 `_require_permission`
（`platform.tenant.read` 在 `:79/:120/:182`，`platform.tenant.update` 在 `:204/:228`；
`identity/api.py:178-179` 抛 FORBIDDEN/403），排在 CSRF 之前。
每格配反证：同 path / 同请求形状，换带权 actor → 2xx（201/202/200）。

复用 `test_platform_tenants.py` 的登录/种子 helper 与 `seeded_platform_admin_role` 夹具。

此处依赖用户可见文案：本文件只断言 `code == "FORBIDDEN"`，不依赖 message。
"""

import uuid

from tests.integration.identity.test_platform_tenants import (
    _create_payload,
    _p_login,
    _seed_platform_role,
    _write_headers,
)
from tests.integration.identity.test_platform_tenants import (
    seeded_platform_admin_role as seeded_platform_admin_role,
)

PASSWORD = "Passw0rd!123"


def _error(response) -> dict:
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload
    return payload


def _create_tenant(client, csrf: str) -> dict:
    created = client.post(
        "/api/v1/tenants",
        json=_create_payload(),
        headers=_write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def test_list_tenants_forbidden_without_read_permission(
    client, db_engine, seeded_platform_admin_role
):
    _seed_platform_role(db_engine, "tenant_noread", ("platform.tenant.create",))
    _p_login(client, "noread@synth.cn", PASSWORD, role_code="tenant_noread")

    denied = client.get("/api/v1/tenants")
    assert denied.status_code == 403, denied.text
    _error(denied)

    _p_login(client, "admin@synth.cn", PASSWORD)
    allowed = client.get("/api/v1/tenants")
    assert allowed.status_code == 200, allowed.text


def test_get_tenant_forbidden_without_read_permission(
    client, db_engine, seeded_platform_admin_role
):
    admin_csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, admin_csrf)
    allowed = client.get(f"/api/v1/tenants/{tenant['id']}")
    assert allowed.status_code == 200, allowed.text

    _seed_platform_role(db_engine, "tenant_noread", ("platform.tenant.create",))
    _p_login(client, "noread@synth.cn", PASSWORD, role_code="tenant_noread")
    denied = client.get(f"/api/v1/tenants/{tenant['id']}")
    assert denied.status_code == 403, denied.text
    _error(denied)


def test_list_tenant_domains_forbidden_without_read_permission(
    client, db_engine, seeded_platform_admin_role
):
    admin_csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, admin_csrf)
    allowed = client.get(f"/api/v1/tenants/{tenant['id']}/domains")
    assert allowed.status_code == 200, allowed.text

    _seed_platform_role(db_engine, "tenant_noread", ("platform.tenant.create",))
    _p_login(client, "noread@synth.cn", PASSWORD, role_code="tenant_noread")
    denied = client.get(f"/api/v1/tenants/{tenant['id']}/domains")
    assert denied.status_code == 403, denied.text
    _error(denied)


def test_create_tenant_domain_forbidden_without_update_permission(
    client, db_engine, seeded_platform_admin_role
):
    admin_csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, admin_csrf)

    allowed = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": f"allowed-{uuid.uuid4().hex[:8]}.synth.example"},
        headers=_write_headers(admin_csrf),
    )
    assert allowed.status_code == 201, allowed.text

    _seed_platform_role(db_engine, "tenant_readonly", ("platform.tenant.read",))
    read_csrf = _p_login(client, "readonly@synth.cn", PASSWORD, role_code="tenant_readonly")
    denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": f"denied-{uuid.uuid4().hex[:8]}.synth.example"},
        headers=_write_headers(read_csrf),
    )
    assert denied.status_code == 403, denied.text
    _error(denied)


def test_verify_tenant_domain_forbidden_without_update_permission(
    client, db_engine, seeded_platform_admin_role
):
    admin_csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, admin_csrf)
    domain = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": f"verify-{uuid.uuid4().hex[:8]}.synth.example"},
        headers=_write_headers(admin_csrf),
    )
    assert domain.status_code == 201, domain.text
    domain_id = domain.json()["data"]["id"]

    allowed = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{domain_id}/verify",
        headers=_write_headers(admin_csrf),
    )
    assert allowed.status_code == 202, allowed.text

    _seed_platform_role(db_engine, "tenant_readonly", ("platform.tenant.read",))
    read_csrf = _p_login(client, "readonly@synth.cn", PASSWORD, role_code="tenant_readonly")
    denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{domain_id}/verify",
        headers=_write_headers(read_csrf),
    )
    assert denied.status_code == 403, denied.text
    _error(denied)
