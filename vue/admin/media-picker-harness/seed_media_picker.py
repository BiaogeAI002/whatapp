"""Seed a throwaway database for the D11 picker real-backend integration run.

Usage (inside Service venv, after `alembic upgrade head`):

    DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_picker_e2e_xxx_test \
      python seed_media_picker.py

Creates: tenant + user/membership + role permissions (messages.read/send,
files.write, conversations.update, connections.read, members.read), one
evolution provider with send_media=supported, an active connection, a contact,
one conversation with a trusted inbound text, a messages quota bucket, and 23
ready `message_attachment` files with canonical MIME values (21 would be enough
to force a second page at the default limit 20; 23 leaves three on page two).

Prints one JSON line with the login credentials and the seeded ids.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Contact, Conversation, Message, QuotaBucket
from app.modules.files.models import FileRecord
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


def main() -> None:
    database_url = os.environ["DATABASE_URL"]
    password = os.environ.get("SEED_PASSWORD", "correct-password-123")
    engine = create_engine(database_url, future=True)
    now = datetime.now(UTC).replace(tzinfo=None)

    with Session(engine) as session:
        tenant = Tenant(
            code="picker-e2e",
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
                period_start=now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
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
        session.commit()

        print(
            json.dumps(
                {
                    "tenant_code": tenant.code,
                    "username": "picker",
                    "password": password,
                    "member_id": str(member.id),
                    "conversation_id": str(conversation.id),
                    "file_ids": [str(row.id) for row in files],
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
