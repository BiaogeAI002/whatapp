"""404 负向覆盖：P 面租户三格（PATCH /tenants/{id}、GET /tenants/{id}/domains、
POST /tenants/{id}/support-access-requests）。

用例对象来自扫描器 `404.missing`（main 8d26252）。

判据：有效 P 会话 + 该 op 权限 + 合法 CSRF / If-Match / body，**只让租户不存在**
→ 404 `RESOURCE_NOT_FOUND`、`message="租户不存在"`、无 `data`、`details is None`。

404 出处（`Service/app/modules/identity/services/`）：
* PATCH        → `tenant_admin.update_tenant` 取行 None（tenant_admin.py:254）；
* domains 列表 → `tenant_admin.list_domains` 存在性预检（tenant_admin.py:346），
  注释明写「tenant 不存在先 404（P 路径防裸 id 探测）」；
* 支持申请     → `support_access.create_request` 存在性预检（support_access.py:169）。
三处都排在 `p_actor` / `_require_permission` / `check_csrf` 之后，因此 404 不会被
401/403 抢；PATCH 另要求合法 If-Match（缺头 428），所以负向也带 `If-Match: "1"`，
版本比对（409）在取行之后，故不存在时先 404。

每格配存在性反证：同 path、同请求形状，只把路径 UUID 换成刚建的真实租户 → 2xx。

注：本文件的 404 断言同时校验 `message == "租户不存在"`——**此处依赖用户可见文案，
改文案时同步改这里**（来源 tenant_admin.py:39 / support_access.py:43）。
"""

import uuid
from datetime import UTC, datetime, timedelta

from tests.integration.identity.test_platform_tenants import (
    _create_payload,
    _p_login,
    _write_headers,
)
from tests.integration.identity.test_platform_tenants import (
    seeded_platform_admin_role as seeded_platform_admin_role,
)

PASSWORD = "Passw0rd!123"


def _assert_tenant_not_found(response) -> None:
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "租户不存在", payload
    assert payload["error"]["details"] is None, payload
    assert "data" not in payload, payload


def _create_tenant(client, csrf: str) -> dict:
    created = client.post(
        "/api/v1/tenants", json=_create_payload(), headers=_write_headers(csrf)
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _support_request_payload() -> dict:
    return {
        "reason": "404 覆盖用合成申请",
        "requested_actions": ["read_messages"],
        "requested_resource_scope": {"conversations": ["synthetic"]},
        "expires_at": (datetime.now(UTC) + timedelta(hours=2)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }


def test_patch_absent_tenant_is_404(client, db_engine, seeded_platform_admin_role):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    denied = client.patch(
        f"/api/v1/tenants/{uuid.uuid4()}",
        json={"name": "404 合成改名"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    _assert_tenant_not_found(denied)

    tenant = _create_tenant(client, csrf)
    allowed = client.patch(
        f"/api/v1/tenants/{tenant['id']}",
        json={"name": "404 合成改名"},
        headers=_write_headers(csrf, **{"If-Match": f'"{tenant["version"]}"'}),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["name"] == "404 合成改名"


def test_tenant_domains_of_absent_tenant_is_404(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    denied = client.get(f"/api/v1/tenants/{uuid.uuid4()}/domains")
    _assert_tenant_not_found(denied)

    tenant = _create_tenant(client, csrf)
    allowed = client.get(f"/api/v1/tenants/{tenant['id']}/domains")
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"] == []


def test_support_access_request_for_absent_tenant_is_404(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    denied = client.post(
        f"/api/v1/tenants/{uuid.uuid4()}/support-access-requests",
        json=_support_request_payload(),
        headers=_write_headers(csrf),
    )
    _assert_tenant_not_found(denied)

    tenant = _create_tenant(client, csrf)
    allowed = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=_support_request_payload(),
        headers=_write_headers(csrf),
    )
    assert allowed.status_code == 201, allowed.text
    assert allowed.json()["data"]["decision"] == "pending"
