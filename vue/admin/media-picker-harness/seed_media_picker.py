"""Seed a throwaway database for the D11 picker real-backend integration run.

Usage (inside Service venv, after `alembic upgrade head`):

    DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_picker_e2e_xxx_test \
      python seed_media_picker.py            # 幂等 seed（含 B2-a 会话 PDF 附件消息）
      python seed_media_picker.py --cleanup  # 只清 B2-a PDF 附件消息的行与字节

Creates: tenant + user/membership + role permissions (messages.read/send,
files.write, conversations.update, connections.read, members.read), one
evolution provider with send_media=supported, an active connection, a contact,
one conversation with a trusted inbound text, a messages quota bucket, 23 ready
`message_attachment` files with canonical MIME values (21 would be enough to
force a second page at the default limit 20; 23 leaves three on page two), and
one inbound media message with a real PDF `message_attachment` (B2-a inline
preview fixture): the PDF bytes are written to `LocalPrivateStorage` quarantine
(not a fake storage_key), the `Message`/`MessageAttachment`/`FileRecord` rows are
linked, and the whole PDF fixture is idempotent (re-running first deletes the
previous rows and bytes).

Prints one JSON line with the login credentials and the seeded ids.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from datetime import UTC, datetime

from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    MessageAttachment,
    QuotaBucket,
)
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity import security as sec
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)

MIMES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}
FILE_COUNT = 23
PERMISSIONS = (
    "messages.read",
    "messages.send",
    "files.write",
    "conversations.update",
    "connections.read",
    "members.read",
)
PDF_EXTERNAL_ID = "wamid.b2a-seed-pdf"
TENANT_CODE = "picker-e2e"


def _minimal_pdf() -> bytes:
    """A valid single-page PDF (xref + trailer) so the seeded bytes are real."""
    content = b"BT /F1 24 Tf 72 720 Td (B2-a seed PDF) Tj ET"
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objs) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1,
        xref,
    )
    return bytes(out)


def _purge_pdf_fixture(
    session: Session,
    storage: LocalPrivateStorage,
    tenant_id: str,
) -> int:
    """Delete the B2-a PDF fixture rows and their storage bytes. Returns rows removed."""
    message = session.execute(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.external_message_id == PDF_EXTERNAL_ID,
        )
    ).scalar_one_or_none()
    if message is None:
        return 0
    removed = 0
    attachment = session.execute(
        select(MessageAttachment).where(
            MessageAttachment.tenant_id == tenant_id,
            MessageAttachment.message_id == message.id,
        )
    ).scalar_one_or_none()
    file_row = None
    if attachment is not None and attachment.file_id is not None:
        file_row = session.get(FileRecord, (tenant_id, attachment.file_id))
    # Order matters for the FK graph: attachment -> file -> message.
    if attachment is not None:
        session.execute(
            delete(MessageAttachment).where(
                MessageAttachment.tenant_id == tenant_id,
                MessageAttachment.message_id == message.id,
            )
        )
        removed += 1
    if file_row is not None:
        try:
            storage.delete(file_row.storage_key)
        except Exception:
            pass
        session.execute(
            delete(FileRecord).where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id == file_row.id,
            )
        )
        removed += 1
    session.execute(
        delete(Message).where(
            Message.tenant_id == tenant_id,
            Message.id == message.id,
        )
    )
    removed += 1
    session.flush()
    return removed


def _seed_pdf_attachment(
    session: Session,
    storage: LocalPrivateStorage,
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    connection_id: str,
    now: datetime,
) -> dict:
    """Idempotent B2-a PDF fixture: real bytes + Message/MessageAttachment/FileRecord."""
    _purge_pdf_fixture(session, storage, tenant_id)

    pdf_bytes = _minimal_pdf()
    file_id = str(uuid.uuid4())
    storage_key = f"tenants/{tenant_id}/attachments/{file_id}.pdf"
    temporary = storage.temporary_upload_path(storage_key)
    with temporary.open("wb") as stream:
        stream.write(pdf_bytes)
        stream.flush()
        os.fsync(stream.fileno())
    storage.commit_quarantine(storage_key)

    file_row = FileRecord(
        tenant_id=tenant_id,
        id=file_id,
        purpose="message_attachment",
        storage_key=storage_key,
        filename="b2a-seed.pdf",
        declared_mime="application/pdf",
        detected_mime="application/pdf",
        size_bytes=len(pdf_bytes),
        sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        status="ready",
        created_by=member_id,
    )
    session.add(file_row)
    session.flush()

    message = Message(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        connection_id=connection_id,
        seq=2,
        direction="inbound",
        kind="media",
        external_message_id=PDF_EXTERNAL_ID,
        occurred_at=now,
    )
    session.add(message)
    session.flush()

    session.add(
        MessageAttachment(
            tenant_id=tenant_id,
            message_id=message.id,
            media_type="document",
            status="ready",
            file_id=file_id,
        )
    )
    session.flush()
    return {
        "message_id": str(message.id),
        "attachment_file_id": file_id,
        "storage_key": storage_key,
        "pdf_bytes": len(pdf_bytes),
    }


def main() -> None:
    database_url = os.environ["DATABASE_URL"]
    password = os.environ.get("SEED_PASSWORD", "correct-password-123")
    cleanup = "--cleanup" in sys.argv
    settings = Settings()
    storage = LocalPrivateStorage(settings.files_private_dir)
    engine = create_engine(database_url, future=True)
    now = datetime.now(UTC).replace(tzinfo=None)

    with Session(engine) as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.code == TENANT_CODE)
        ).scalar_one_or_none()

        if cleanup:
            if tenant is not None:
                removed = _purge_pdf_fixture(session, storage, tenant.id)
                session.commit()
                print(json.dumps({"cleanup": True, "removed_rows": removed}))
            else:
                print(json.dumps({"cleanup": True, "removed_rows": 0}))
            return

        if tenant is None:
            tenant = Tenant(
                code=TENANT_CODE,
                name="Picker E2E",
                status="active",
                timezone="Asia/Shanghai",
            )
            session.add(tenant)
            session.flush()

            user = User(
                email_normalized="picker-e2e@synth.cn",
                password_hash=sec.hash_password(password),
                disabled=False,
            )
            session.add(user)
            session.flush()

            member = Membership(
                tenant_id=tenant.id,
                user_id=user.id,
                login_name="picker",
                display_name="Picker FE",
                status="active",
                authz_version=1,
            )
            session.add(member)
            session.flush()

            role = Role(tenant_id=tenant.id, name="picker-role", enabled=True)
            session.add(role)
            session.flush()
            for code in PERMISSIONS:
                session.add(
                    RolePermission(
                        tenant_id=tenant.id,
                        role_id=role.id,
                        permission_code=code,
                    )
                )
            session.add(
                MemberRole(
                    tenant_id=tenant.id,
                    membership_id=member.id,
                    role_id=role.id,
                )
            )

            provider = ProviderConfig(
                tenant_id=tenant.id,
                provider="evolution",
                name="picker-provider",
                secret_ref=None,
                capabilities={"messaging": "unverified", "send_media": "supported"},
                enabled=True,
            )
            session.add(provider)
            session.flush()

            connection = BusinessConnection(
                tenant_id=tenant.id,
                provider_config_id=provider.id,
                provider="evolution",
                external_business_id="picker-instance",
                name="picker-connection",
                status="active",
                authorized_at=now,
                last_checked_at=now,
            )
            contact = Contact(
                tenant_id=tenant.id,
                phone_e164="+8613800000000",
                display_name="Picker Contact",
                source="provider",
                suppressed=False,
            )
            session.add_all((connection, contact))
            session.flush()

            conversation = Conversation(
                tenant_id=tenant.id,
                connection_id=connection.id,
                contact_id=contact.id,
                external_chat_id="8613800000000@s.whatsapp.net",
                last_message_at=now,
                last_inbound_at=now,
                last_message_seq=1,
            )
            session.add(conversation)
            session.flush()

            session.add(
                Message(
                    tenant_id=tenant.id,
                    conversation_id=conversation.id,
                    connection_id=connection.id,
                    seq=1,
                    direction="inbound",
                    kind="text",
                    body="你好，我想看下资料。",
                    external_message_id="wamid.picker-e2e-basis",
                    occurred_at=now,
                )
            )
            session.add(
                QuotaBucket(
                    tenant_id=tenant.id,
                    metric="messages",
                    period_start=now.replace(
                        day=1, hour=0, minute=0, second=0, microsecond=0
                    ),
                    limit=50,
                    reserved=0,
                    consumed=0,
                )
            )

            files: list[FileRecord] = []
            for index in range(FILE_COUNT):
                mime = list(MIMES)[index % len(MIMES)]
                files.append(
                    FileRecord(
                        tenant_id=tenant.id,
                        purpose="message_attachment",
                        storage_key=f"e2e/{uuid.uuid4().hex}",
                        filename=f"seed-{index:02d}.{MIMES[mime]}",
                        declared_mime=mime,
                        detected_mime=mime,
                        size_bytes=1024 + index,
                        sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
                        status="ready",
                        created_by=member.id,
                    )
                )
            session.add_all(files)
            session.flush()
        else:
            member = session.execute(
                select(Membership).where(
                    Membership.tenant_id == tenant.id,
                    Membership.login_name == "picker",
                )
            ).scalar_one()
            connection = session.execute(
                select(BusinessConnection).where(
                    BusinessConnection.tenant_id == tenant.id
                )
            ).scalar_one()
            conversation = session.execute(
                select(Conversation).where(Conversation.tenant_id == tenant.id)
            ).scalar_one()

        pdf = _seed_pdf_attachment(
            session,
            storage,
            tenant.id,
            member.id,
            conversation.id,
            connection.id,
            now,
        )
        session.commit()

        print(
            json.dumps(
                {
                    "tenant_code": tenant.code,
                    "username": "picker",
                    "password": password,
                    "member_id": str(member.id),
                    "conversation_id": str(conversation.id),
                    "pdf_message_id": pdf["message_id"],
                    "pdf_file_id": pdf["attachment_file_id"],
                    "pdf_storage_key": pdf["storage_key"],
                    "pdf_bytes": pdf["pdf_bytes"],
                    "files_private_dir": str(storage.root),
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
