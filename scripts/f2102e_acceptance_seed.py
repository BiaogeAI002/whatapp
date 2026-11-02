"""Seed isolated F21.02-E message reconciliation browser acceptance data."""

import argparse
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    QuotaBucket,
)
from app.modules.identity import security as sec
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2102e-seed.json")
    args = parser.parse_args()

    settings = Settings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(settings.database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    current = _now()
    tenant_id = str(uuid.uuid4())
    tenant_code = f"acme-f2102e-{uuid.uuid4().hex[:6]}"
    password = "f2102e-acceptance-123"
    username = "f2102e-operator"
    user_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    provider_id = str(uuid.uuid4())
    connection_id = str(uuid.uuid4())
    contact_id = str(uuid.uuid4())
    conversation_id = str(uuid.uuid4())
    basis_id = str(uuid.uuid4())
    instance = f"f2102e-instance-{uuid.uuid4().hex[:10]}"
    external_number = f"86138{uuid.uuid4().int % 10**8:08d}"
    external_chat_id = f"{external_number}@s.whatsapp.net"
    permissions = (
        "messages.read",
        "messages.send",
        "connections.read",
        "quick_replies.read",
    )

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F21.02-E message reconciliation acceptance",
            description="Synthetic browser acceptance for unknown message reconciliation",
            status="active",
            timezone="Pacific/Honolulu",
        )
        user = User(
            id=user_id,
            email_normalized=f"{username}-{uuid.uuid4().hex[:8]}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            mfa_secret_ref=None,
            disabled=False,
        )
        member = Membership(
            id=membership_id,
            tenant_id=tenant_id,
            user_id=user_id,
            login_name=username,
            display_name=username,
            status="active",
            authz_version=1,
        )
        role = Role(
            tenant_id=tenant_id,
            id=role_id,
            name=f"f2102e-role-{uuid.uuid4().hex[:8]}",
            enabled=True,
        )
        provider = ProviderConfig(
            tenant_id=tenant_id,
            id=provider_id,
            provider="evolution",
            name="F21.02-E acceptance provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        connection = BusinessConnection(
            tenant_id=tenant_id,
            id=connection_id,
            provider_config_id=provider_id,
            provider="evolution",
            external_business_id=instance,
            external_number_id=external_chat_id,
            name="F21.02-E acceptance connection",
            note="Synthetic message reconciliation acceptance",
            phone_e164="+8613800000000",
            status="active",
            authorized_at=current,
            last_checked_at=current,
            last_error_code=None,
        )
        contact = Contact(
            tenant_id=tenant_id,
            id=contact_id,
            phone_e164=f"+{external_number}",
            display_name="F21.02-E 对账联系人",
            tags=[],
            source="provider",
            suppressed=False,
            erased_at=None,
        )
        conversation = Conversation(
            tenant_id=tenant_id,
            id=conversation_id,
            connection_id=connection_id,
            contact_id=contact_id,
            external_chat_id=external_chat_id,
            last_message_at=current,
            last_inbound_at=current,
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        basis = Message(
            tenant_id=tenant_id,
            id=basis_id,
            conversation_id=conversation_id,
            connection_id=connection_id,
            seq=1,
            direction="inbound",
            kind="text",
            body="请验证未知发送状态对账",
            external_message_id=f"wamid.inbound.{uuid.uuid4().hex}",
            occurred_at=current,
        )
        bucket = QuotaBucket(
            tenant_id=tenant_id,
            metric="messages",
            period_start=current.replace(
                day=1,
                hour=0,
                minute=0,
                second=0,
                microsecond=0,
            ),
            limit=20,
            reserved=0,
            consumed=0,
        )
        session.add(tenant)
        session.flush()
        session.add(user)
        session.flush()
        session.add_all([member, role])
        session.flush()
        session.add(provider)
        session.flush()
        session.add(connection)
        session.flush()
        session.add_all([contact, conversation])
        session.flush()
        session.add_all([basis, bucket])
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role_id,
                    permission_code=code,
                )
                for code in permissions
            ]
        )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=membership_id,
                role_id=role_id,
            )
        )
        session.commit()

    evidence = {
        "tenant_id": tenant_id,
        "tenant_code": tenant_code,
        "username": username,
        "password": password,
        "membership_id": membership_id,
        "connection_id": connection_id,
        "instance": instance,
        "external_chat_id": external_chat_id,
        "conversation_id": conversation_id,
        "basis_id": basis_id,
    }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "conversation_id": conversation_id,
                "connection_id": connection_id,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
