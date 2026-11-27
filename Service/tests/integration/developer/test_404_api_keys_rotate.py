"""404 资源不存在：POST /api-keys/{id}/rotate（v8 口径）。

404 出处：`developer/service.py:296-297` 的 `_KEY_NOT_FOUND`（"API 密钥不存在"）。
门序：`_guard`（401 → `api_keys.rotate` 403 → CSRF）→ `If-Match`/`Idempotency-Key`
（缺头 428/400）→ 幂等回放查询 → 按 tenant+id 取行，取不到才 404。
因此负向请求带合法会话、合法 CSRF、`If-Match: "1"`、16+ 字符 Idempotency-Key，
只让 id 不存在，404 不会被 401/403/428 抢。

正证：先签一把真实 key，同一 actor、同一 path、`If-Match: "1"` → 200 且 version 2，
证明 404 来自 id 而不是路径/权限/版本头。
"""

import uuid
from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, key: str | None = None, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        value["Idempotency-Key"] = key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _create_body(connection_ids: list[str]) -> dict:
    return {
        "name": "404 rotate 样板 key",
        "scopes": ["connections.read"],
        "resource_scope": {"connection_ids": connection_ids},
        "expires_at": (datetime.now(UTC) + timedelta(days=1))
        .isoformat()
        .replace("+00:00", "Z"),
    }


def test_rotate_absent_api_key_is_404(
    client, developer_operator, make_developer_connections
):
    actor = developer_operator()
    connections = make_developer_connections(actor["tenant"]["id"], count=1)
    absent_id = str(uuid.uuid4())

    missing = client.post(
        f"/api/v1/api-keys/{absent_id}/rotate",
        headers=_headers(
            actor["csrf"], key=f"nf-rotate-{uuid.uuid4().hex[:12]}", version=1
        ),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "API 密钥不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 正证：真实 key 的同一请求越过 404，落到轮换成功（version 1 → 2）。
    created = client.post(
        "/api/v1/api-keys",
        json=_create_body([row["id"] for row in connections]),
        headers=_headers(actor["csrf"], key=f"nf-rotate-create-{uuid.uuid4().hex[:8]}"),
    )
    assert created.status_code == 201, created.text
    key_id = created.json()["data"]["key"]["id"]

    rotated = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=_headers(
            actor["csrf"], key=f"nf-rotate-real-{uuid.uuid4().hex[:12]}", version=1
        ),
    )
    assert rotated.status_code == 200, rotated.text
    data = rotated.json()["data"]
    assert data["key"]["id"] == key_id
    assert data["key"]["version"] == 2
