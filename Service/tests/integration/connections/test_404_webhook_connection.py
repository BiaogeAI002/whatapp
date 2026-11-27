"""404 资源不存在：POST /webhooks/provider/{id}（v8 口径）。

404 出处：`connections/service.py:1224-1225` 的 `_CONNECTION_NOT_FOUND`（"连接不存在"）。
这是 O 面端点（无会话），门序只有 `X-WA-Webhook-Token` 头必填（缺头 422）；
服务先按 id 查连接（不带租户），取不到 → 404，**之后**才验 webhook token。
部署前提：`settings.evolution_webhook_token` 必须非空，否则先 503——本文件用
`tests/integration/connections/helpers.py` 的 `configure()`（setup_connection 内调）
把 token 置成 "webhook-secret"，与既有 webhook 用例同一套夹具。

正证：真实 connection_id + **错误 token** → 越过 404 落到 401「webhook 认证失败」，
证明 404 只由 id 造成，而不是 token/形状。
"""

import uuid

from tests.integration.connections.helpers import FakeAdapter, setup_connection


def test_webhook_absent_connection_is_404(client, seed_operator):
    fake = FakeAdapter()
    _, _, connection_id = setup_connection(client, seed_operator, fake)
    absent_id = str(uuid.uuid4())
    headers = {"X-WA-Webhook-Token": "webhook-secret"}

    missing = client.post(
        f"/api/v1/webhooks/provider/{absent_id}", json={}, headers=headers
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "连接不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 正证：真实连接 + 错误 token → 越过 404，401「webhook 认证失败」。
    found = client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json={},
        headers={"X-WA-Webhook-Token": "wrong-token"},
    )
    assert found.status_code == 401, found.text
    assert found.json()["error"]["code"] == "AUTH_REQUIRED", found.text
