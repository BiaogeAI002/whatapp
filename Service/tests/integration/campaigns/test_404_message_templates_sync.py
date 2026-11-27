"""404 资源不存在：POST /message-templates/sync（v8 口径）。

404 出处：`message_templates/service.py:105-106`「连接不存在」。
门序：`_member_context(..., mutation=True)` = 401 → `message_templates.sync` 403 → CSRF，
之后才是按 tenant+connection_id 取连接；取不到 → 404。
body `SyncMessageTemplatesRequest` 只收 `connection_id: UUID`（`extra="forbid"`），
负向给合法 UUID，避免 422 抢先。

正证：同 actor、同 path、同样 Idempotency-Key 形状，只换成真实 connection_id
→ 202（落 `message_template_sync` 作业）；证明 404 只由 id 造成。
"""

import uuid

from tests.integration.campaigns.test_403_campaigns import _headers


def test_sync_absent_connection_is_404(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    absent_id = str(uuid.uuid4())

    missing = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": absent_id},
        headers=_headers(editor, key=f"nf-sync-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "连接不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 正证：真实 connection_id → 越过 404，落 202 同步作业。
    found = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(editor, key=f"nf-sync-real-{uuid.uuid4().hex[:12]}"),
    )
    assert found.status_code == 202, found.text
    assert found.json()["data"]["kind"] == "message_template_sync"
