"""404 资源不存在：DELETE /api-keys/{id}（404 缺口样板，v8 口径）。

判据：
1. 有效会话 + `api_keys.revoke` + 合法 CSRF，只让资源不存在 → 404
   `RESOURCE_NOT_FOUND`，无 data、details 为 None；
2. 反证：先签一把真实 key，同一 actor/同一 path 删除 → 204；
3. 404 出处：`developer/api.py:236` 的 `_guard(...)` 之后，
   `app/modules/developer/service.py:346`（`revoke_api_key`）按
   `tenant_id + id` 查不到后抛 RESOURCE_NOT_FOUND。
"""

import uuid
from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, idempotency_key: str | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": csrf}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    return value


def test_delete_absent_api_key_is_404(client, developer_operator, make_developer_connections):
    actor = developer_operator()
    connections = make_developer_connections(actor["tenant"]["id"], count=1)
    absent_id = str(uuid.uuid4())

    missing = client.delete(
        f"/api/v1/api-keys/{absent_id}",
        headers=_headers(actor["csrf"]),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 反证：先签发一把真实 key，同一 path 删除 → 204。
    body = {
        "name": "404 样板 key",
        "scopes": ["connections.read"],
        "resource_scope": {"connection_ids": [row["id"] for row in connections]},
        "expires_at": (datetime.now(UTC) + timedelta(days=1))
        .isoformat()
        .replace("+00:00", "Z"),
    }
    created = client.post(
        "/api/v1/api-keys",
        json=body,
        headers=_headers(actor["csrf"], idempotency_key=f"nf-key-{uuid.uuid4().hex[:12]}"),
    )
    assert created.status_code == 201, created.text
    key_id = created.json()["data"]["key"]["id"]

    allowed = client.delete(
        f"/api/v1/api-keys/{key_id}",
        headers=_headers(actor["csrf"]),
    )
    assert allowed.status_code == 204, allowed.text
