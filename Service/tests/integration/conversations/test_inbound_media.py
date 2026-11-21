"""F06.02B inbound image/document normalization."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Message, MessageAttachment


def _payload(instance: str, *, media_type: str, caption: str) -> dict:
    message_id = f"wamid.{uuid.uuid4().hex}"
    media = (
        {"imageMessage": {"caption": caption, "mimetype": "image/jpeg"}}
        if media_type == "image"
        else {
            "documentMessage": {
                "caption": caption,
                "mimetype": "application/pdf",
                "fileName": "contract.pdf",
            }
        }
    )
    return {
        "event": "messages.upsert",
        "instance": instance,
        "date_time": "2026-11-20T10:00:00.000Z",
        "data": {
            "key": {
                "remoteJid": "8613800000000@s.whatsapp.net",
                "fromMe": False,
                "id": message_id,
            },
            "pushName": "Media Sender",
            "message": media,
            "messageTimestamp": 1_763_632_800,
        },
    }


def test_image_and_document_create_pending_attachments(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
    caplog,
):
    headers = {
        "Origin": "http://testserver",
        "X-WA-Webhook-Token": "webhook-secret",
    }
    for media_type, caption in (("image", "现场照片"), ("document", "合同附件")):
        response = client.post(
            f"/api/v1/webhooks/provider/{conversation_setup['connection_id']}",
            json=_payload(
                conversation_setup["instance"],
                media_type=media_type,
                caption=caption,
            ),
            headers=headers,
        )
        assert response.status_code == 200, response.text

    with Session(db_engine) as session:
        messages = list(
            session.execute(select(Message).order_by(Message.seq)).scalars()
        )
        attachments = list(
            session.execute(
                select(MessageAttachment)
                .join(
                    Message,
                    Message.id == MessageAttachment.message_id,
                )
                .order_by(Message.seq)
            ).scalars()
        )

    assert [row.kind for row in messages] == ["media", "media"]
    assert [row.caption for row in messages] == ["现场照片", "合同附件"]
    assert [row.media_type for row in attachments] == ["image", "document"]
    assert [row.status for row in attachments] == ["pending_fetch", "pending_fetch"]
    logs = [
        row for row in caplog.records if getattr(row, "event", None) == "media_attachment"
    ]
    assert len(logs) == 2
    assert {row.media_state for row in logs} == {"pending_fetch"}
    assert {row.tenant_id for row in logs} == {conversation_setup["tenant"]["id"]}
    assert {row.message_id for row in logs} == {row.id for row in messages}
    assert {row.attachment_id for row in logs} == {row.id for row in attachments}
    serialized = "\n".join(repr(row.__dict__) for row in logs)
    assert "现场照片" not in serialized
    assert "合同附件" not in serialized
    assert "contract.pdf" not in serialized


def test_media_webhook_replay_does_not_duplicate_attachment(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
):
    payload = _payload(
        conversation_setup["instance"],
        media_type="image",
        caption="一次",
    )
    headers = {
        "Origin": "http://testserver",
        "X-WA-Webhook-Token": "webhook-secret",
    }
    for _ in range(2):
        response = client.post(
            f"/api/v1/webhooks/provider/{conversation_setup['connection_id']}",
            json=payload,
            headers=headers,
        )
        assert response.status_code == 200, response.text

    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Message)) == 1
        assert (
            session.scalar(select(func.count()).select_from(MessageAttachment))
            == 1
        )
