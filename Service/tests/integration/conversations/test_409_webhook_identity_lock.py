"""409：身份写锁被占用时，入站 webhook 报 STATE_CONFLICT。

可达点：conversations/service.py:799-803 `_identity_write_lock` 的
`GET_LOCK(:name, 5)` 拿不到锁即抛 409「联系人身份忙，请稍后重试」；
锁名由 :891 `wa-identity:{sha256(tenant:identity_type:external_id)[:52]}` 决定，
在 :892 被 `_contact_for_identity` 使用，入站 messages.upsert 路径经
connections/service.py:1325 `ingest_inbound_message` 走到这里。

构造方式：测试侧先用自己的连接占住同名 GET_LOCK，再打 webhook，
服务端 5 秒超时后返回 409；释放锁后同一路径返回 200（正控）。
"""

import hashlib
from typing import Any
from uuid import uuid4

from sqlalchemy import text

_WEBHOOK_HEADERS = {"X-WA-Webhook-Token": "webhook-secret"}
_REMOTE_JID = "8613812345678@s.whatsapp.net"
_EXTERNAL_ID = "8613812345678"
_LOCK_BUSY_MESSAGE = "联系人身份忙，请稍后重试"


def _lock_name(tenant_id: str) -> str:
    digest = hashlib.sha256(
        f"{tenant_id}:msisdn:{_EXTERNAL_ID}".encode()
    ).hexdigest()
    return f"wa-identity:{digest[:52]}"


def _payload(instance: str, message_id: str) -> dict[str, Any]:
    return {
        "event": "messages.upsert",
        "instance": instance,
        "date_time": "2026-10-23T06:10:00Z",
        "data": {
            "key": {"remoteJid": _REMOTE_JID, "fromMe": False, "id": message_id},
            "pushName": "Identity Lock",
            "message": {"conversation": "identity lock"},
            "messageTimestamp": 1760000000,
        },
    }


def _post(client, connection_id: str, payload: dict[str, Any]):
    return client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json=payload,
        headers=_WEBHOOK_HEADERS,
    )


def test_inbound_webhook_returns_409_when_identity_lock_is_held(
    client, conversation_setup, configure_inbound_adapter, db_engine
):
    setup = conversation_setup
    lock_name = _lock_name(setup["tenant"]["id"])
    holder = db_engine.connect()
    try:
        acquired = holder.execute(
            text("SELECT GET_LOCK(:name, 5)"), {"name": lock_name}
        ).scalar_one()
        assert acquired == 1, "测试侧未能占住身份写锁，409 分支无法验证"

        blocked = _post(
            client,
            setup["connection_id"],
            _payload(setup["instance"], f"wamid.{uuid4().hex}"),
        )
        assert blocked.status_code == 409, blocked.text
        body = blocked.json()
        assert body["error"]["code"] == "STATE_CONFLICT", body
        assert body["error"]["message"] == _LOCK_BUSY_MESSAGE, body
    finally:
        holder.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": lock_name})
        holder.close()

    # 正控：锁释放后同一条路径照常落消息，说明 409 只来自锁竞争而非请求本身非法
    ok = _post(
        client,
        setup["connection_id"],
        _payload(setup["instance"], f"wamid.{uuid4().hex}"),
    )
    assert ok.status_code == 200, ok.text
