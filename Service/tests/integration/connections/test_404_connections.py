"""404 资源不存在：connections 三格（v8 口径）。

用例对象来自扫描器 `404.missing`（main 9d0ea04，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET   /api/v1/connections/{param}/capabilities
    GET   /api/v1/connections/{param}/events
    PATCH /api/v1/connections/{param}

判据：有效会话 + 该 op 权限 + 合法 CSRF/If-Match/body，**只让连接不存在**
→ 404 `RESOURCE_NOT_FOUND`、`message="连接不存在"`、无 `data`、`details is None`。

404 出处（`Service/app/modules/connections/service.py`）：
* capabilities → `get_connection_capabilities`（:364）的 `_CONNECTION_NOT_FOUND`（:373）；
* events → `list_connection_events`（:380）的同类抛点（:395）；
* PATCH → `update_connection`（:1043）的同类抛点（:1058）。
三处都在 `_guard`（权限 + CSRF）之后，因此 404 不会被 401/403 抢；PATCH 另要求
合法 If-Match（缺头会 428），所以负向也带 `If-Match: "1"`。

写法约束：URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
CODES = (
    "connections.read",
    "connections.create",
    "connections.update",
    "connections.revoke",
)


def _headers(csrf: str, *, key: str | None = None, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        value["Idempotency-Key"] = key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _configure_evolution(client) -> None:
    settings = client.app.state.settings
    object.__setattr__(settings, "evolution_base_url", "http://evolution.test")
    object.__setattr__(settings, "evolution_api_key", "provider-secret")
    object.__setattr__(settings, "evolution_webhook_token", "webhook-secret")


def _make_connection(client, csrf: str) -> dict:
    _configure_evolution(client)
    provider = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers=_headers(csrf, key=f"nf-prov-{uuid.uuid4().hex[:12]}"),
    )
    assert provider.status_code == 201, provider.text
    created = client.post(
        "/api/v1/connections",
        json={
            "name": "404 样板连接",
            "provider_config_id": provider.json()["data"]["id"],
        },
        headers=_headers(csrf, key=f"nf-conn-{uuid.uuid4().hex[:12]}"),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _assert_not_found(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "连接不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_capabilities_absent_connection_is_404(client, seed_operator):
    _, csrf = seed_operator(codes=CODES)
    connection = _make_connection(client, csrf)

    allowed = client.get(
        f"/api/v1/connections/{connection['id']}/capabilities",
        headers=_headers(csrf),
    )
    assert allowed.status_code == 200, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.get(
        f"/api/v1/connections/{absent_id}/capabilities",
        headers=_headers(csrf),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_events_absent_connection_is_404(client, seed_operator):
    _, csrf = seed_operator(codes=CODES)
    connection = _make_connection(client, csrf)

    allowed = client.get(
        f"/api/v1/connections/{connection['id']}/events",
        headers=_headers(csrf),
    )
    assert allowed.status_code == 200, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.get(
        f"/api/v1/connections/{absent_id}/events",
        headers=_headers(csrf),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_patch_absent_connection_is_404(client, seed_operator):
    _, csrf = seed_operator(codes=CODES)
    connection = _make_connection(client, csrf)

    allowed = client.patch(
        f"/api/v1/connections/{connection['id']}",
        json={"name": "存在的连接改名"},
        headers=_headers(
            csrf,
            key=f"nf-patch-{uuid.uuid4().hex[:12]}",
            version=connection["version"],
        ),
    )
    assert allowed.status_code == 200, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.patch(
        f"/api/v1/connections/{absent_id}",
        json={"name": "不存在的连接改名"},
        headers=_headers(
            csrf,
            key=f"nf-patch-{uuid.uuid4().hex[:12]}",
            version=1,
        ),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)
