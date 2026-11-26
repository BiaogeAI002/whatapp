"""F06.02B attachment schema and File ownership constraints."""

import hashlib
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.conversations.models import (
    Conversation,
    Message,
    MessageAttachment,
)
from app.modules.files.models import FileRecord


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _media_message(session: Session, setup: dict) -> Message:
    conversation = Conversation(
        tenant_id=setup["tenant"]["id"],
        connection_id=setup["connection_id"],
        contact_id=setup["contact_id"],
        external_chat_id="8613800000000@s.whatsapp.net",
        last_message_seq=1,
        archived=False,
        starred=False,
    )
    session.add(conversation)
    session.flush()
    message = Message(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation.id,
        connection_id=setup["connection_id"],
        seq=1,
        direction="inbound",
        kind="media",
        caption="合同",
        external_message_id="wamid.media-1",
        occurred_at=_now(),
    )
    session.add(message)
    session.flush()
    return message


def test_message_attachment_reuses_a_system_owned_private_file(
    conversation_setup,
    db_engine,
):
    with Session(db_engine) as session:
        message = _media_message(session, conversation_setup)
        content = b"%PDF-1.4 private"
        file_row = FileRecord(
            tenant_id=conversation_setup["tenant"]["id"],
            purpose="message_attachment",
            storage_key=(
                f"tenants/{conversation_setup['tenant']['id']}"
                f"/message-media/{message.id}"
            ),
            filename="contract.pdf",
            declared_mime="application/pdf",
            detected_mime="application/pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            status="quarantined",
            upload_token_hash=None,
            upload_expires_at=None,
            uploaded_at=_now(),
            expires_at=None,
            scan_engine=None,
            scan_checked_at=None,
            error_code=None,
            created_by=None,
            created_at=_now(),
            updated_at=_now(),
            version=1,
        )
        session.add(file_row)
        session.flush()
        attachment = MessageAttachment(
            tenant_id=conversation_setup["tenant"]["id"],
            message_id=message.id,
            media_type="document",
            status="scanning",
            file_id=file_row.id,
            fetch_attempt=1,
            scan_attempt=0,
            next_retry_at=None,
            lease_until=None,
            lease_generation=1,
            error_code=None,
        )
        session.add(attachment)
        session.commit()

        stored = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id
                == conversation_setup["tenant"]["id"],
                MessageAttachment.message_id == message.id,
            )
        ).scalar_one()
        stored_file = session.get(
            FileRecord,
            (conversation_setup["tenant"]["id"], file_row.id),
        )

    assert stored.file_id == file_row.id
    assert stored.status == "scanning"
    assert stored_file is not None
    assert stored_file.created_by is None


def test_message_attachment_allows_member_creator_for_outbound_media(
    conversation_setup,
    db_engine,
):
    """T04-C：出站媒体 File 由 M 上传，message_attachment 不再要求 created_by IS NULL。"""

    with Session(db_engine) as session:
        _media_message(session, conversation_setup)
        file_row = FileRecord(
            tenant_id=conversation_setup["tenant"]["id"],
            purpose="message_attachment",
            storage_key=(
                f"tenants/{conversation_setup['tenant']['id']}"
                f"/quarantine/{uuid.uuid4()}"
            ),
            filename="outbound.png",
            declared_mime="image/png",
            detected_mime="image/png",
            size_bytes=1,
            sha256="0" * 64,
            status="quarantined",
            upload_token_hash=None,
            upload_expires_at=None,
            uploaded_at=_now(),
            expires_at=None,
            scan_engine=None,
            scan_checked_at=None,
            error_code=None,
            created_by=conversation_setup["member_id"],
            created_at=_now(),
            updated_at=_now(),
            version=1,
        )
        session.add(file_row)
        session.commit()
        stored = session.get(
            FileRecord,
            (conversation_setup["tenant"]["id"], file_row.id),
        )
    assert stored is not None
    assert stored.created_by == conversation_setup["member_id"]


def test_contact_import_still_requires_creator(
    conversation_setup,
    db_engine,
):
    """chk_files_creator_shape 只对 message_attachment 放宽，联系人导入仍必须带创建者。"""

    with Session(db_engine) as session:
        session.add(
            FileRecord(
                tenant_id=conversation_setup["tenant"]["id"],
                purpose="contact_import",
                storage_key=(
                    f"tenants/{conversation_setup['tenant']['id']}"
                    f"/quarantine/{uuid.uuid4()}"
                ),
                filename="contacts.csv",
                declared_mime="text/csv",
                detected_mime="text/csv",
                size_bytes=1,
                sha256="0" * 64,
                status="ready",
                upload_token_hash=None,
                upload_expires_at=_now(),
                uploaded_at=_now(),
                expires_at=None,
                scan_engine=None,
                scan_checked_at=None,
                error_code=None,
                created_by=None,
                created_at=_now(),
                updated_at=_now(),
                version=1,
            )
        )
        with pytest.raises(OperationalError, match="chk_files_"):
            session.commit()
        session.rollback()
