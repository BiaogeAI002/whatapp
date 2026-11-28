"""409 一格：POST /message-templates/sync —— 同一 Idempotency-Key 用于不同连接。

幂等键的作用域按 `request_hash` 区分，而 `_sync_hash`（`message_templates/service.py:77`）
只哈希 `connection_id`；同键不同连接 → `find_idempotency_record` 抛 409
（`developer/idempotency.py:72-73`，文案「幂等键已用于不同请求」）。

正控：同键同连接重放 → 200 回放同一作业（`created=False`），证明 409 来自 hash 不一致。
"""

import uuid

from tests.integration.campaigns.test_403_campaigns import _headers


def test_sync_same_idempotency_key_for_another_connection_is_409(
    client, campaign_setup
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    key = f"sync-scope-{uuid.uuid4().hex}"

    first = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(editor, key=key),
    )
    assert first.status_code == 202, first.text
    job_id = first.json()["data"]["id"]

    conflict = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["second_connection_id"]},
        headers=_headers(editor, key=key),
    )
    assert conflict.status_code == 409, conflict.text
    error = conflict.json()["error"]
    assert error["code"] == "STATE_CONFLICT", error
    assert error["message"] == "幂等键已用于不同请求", error

    # 正控：同键 + 原连接重放 → 200 且回放同一作业，不产生新作业。
    replay = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(editor, key=key),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["id"] == job_id
