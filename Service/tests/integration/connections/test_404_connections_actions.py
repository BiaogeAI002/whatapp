"""404 资源不存在：connections 五个动作格（v8 口径）。

用例对象来自扫描器 `404.missing`（绿基线 24cdae8）：

    POST /api/v1/connections/{param}/onboarding
    POST /api/v1/connections/{param}/assignments
    POST /api/v1/connections/{param}/check
    POST /api/v1/connections/{param}/revoke
    POST /api/v1/connections/{param}/archive

判据：有效会话 + 该 op 权限 + 合法 CSRF/body，**只让连接不存在**
→ 404 `RESOURCE_NOT_FOUND`、`message="连接不存在"`、无 `data`、`details is None`。

404 出处（`Service/app/modules/connections/service.py`，都在 `_guard` 的权限 + CSRF 之后）：
* onboarding   → `start_onboarding`（:1114）；
* assignments  → `assign_connection` 的连接行查找（:321，组织不存在是 :329 的另一条文案）；
* check        → `check_connection`（:846）；
* revoke       → `revoke_connection`（:891）；
* archive      → `archive_connection`（:914）。
这些路由都只带 `dependencies=[Depends(M_SESSION)]`（只管 401），权限/CSRF 在 handler 体内。
archive 在取行之后还有一道状态门（只允许 disabled/revoked/error），所以负向先撞 404、不会先撞 409。

每格配存在性反证：同 path、同请求形状，把路径 UUID 换成刚建的真实连接 → 2xx
（check/revoke 202、archive 200、assignments 201、onboarding 200 或 201）。

写法约束：URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
注：本文件的 404 断言同时校验 `message == "连接不存在"`——**此处依赖用户可见文案，
改文案时同步改这里**。
"""

import uuid

from helpers import FakeAdapter, headers, setup_connection

CODES = (
    "connections.read",
    "connections.create",
    "connections.update",
    "connections.revoke",
)


def _assert_not_found(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "连接不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def _fake_setup(client, seed_operator):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    return tenant, csrf, connection_id


def test_check_absent_connection_is_404(client, seed_operator):
    _, csrf, connection_id = _fake_setup(client, seed_operator)

    allowed = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, f"nf-check-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code == 202, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/connections/{absent_id}/check",
        headers=headers(csrf, f"nf-check-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_revoke_absent_connection_is_404(client, seed_operator):
    _, csrf, connection_id = _fake_setup(client, seed_operator)

    allowed = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, f"nf-revoke-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code == 202, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/connections/{absent_id}/revoke",
        headers=headers(csrf, f"nf-revoke-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_archive_absent_connection_is_404(client, seed_operator):
    _, csrf, connection_id = _fake_setup(client, seed_operator)

    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, f"nf-archive-prev-{uuid.uuid4().hex[:12]}"),
    )
    assert revoked.status_code == 202, revoked.text
    allowed = client.post(
        f"/api/v1/connections/{connection_id}/archive",
        headers=headers(csrf, f"nf-archive-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["status"] == "archived"

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/connections/{absent_id}/archive",
        headers=headers(csrf, f"nf-archive-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_assignments_absent_connection_is_404(
    client, seed_operator, make_organization
):
    tenant, csrf, connection_id = _fake_setup(client, seed_operator)
    organization_id = make_organization(tenant_id=tenant["id"], name="404 支撑组")["id"]
    body = {"organization_id": organization_id, "actions": ["connections.read"]}

    allowed = client.post(
        f"/api/v1/connections/{connection_id}/assignments",
        json=body,
        headers=headers(csrf, f"nf-assign-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code == 201, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/connections/{absent_id}/assignments",
        json=body,
        headers=headers(csrf, f"nf-assign-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_onboarding_absent_connection_is_404(client, seed_operator):
    _, csrf, connection_id = _fake_setup(client, seed_operator)

    allowed = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=headers(csrf, f"nf-onboarding-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code in {200, 201}, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/connections/{absent_id}/onboarding",
        headers=headers(csrf, f"nf-onboarding-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)
