"""Seed isolated F21.02 manual unknown reconciliation browser acceptance data."""

import argparse
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyotp
from app import db
from app.core.config import Settings
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)
from sqlalchemy.engine import make_url


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _add_tenant_graph(
    session: Any,
    *,
    label: str,
    user: User,
    now: datetime,
    login_name: str | None = None,
    permissions: tuple[str, ...] = (),
) -> dict[str, Any]:
    suffix = uuid.uuid4().hex[:10]
    tenant = Tenant(
        code=f"f2102-reconcile-{label}-{suffix}",
        name=f"F21.02 manual reconciliation {label}",
        description="Synthetic browser acceptance; no provider call",
        status="active",
        timezone="Pacific/Honolulu",
    )
    session.add(tenant)
    session.flush()

    member = Membership(
        tenant_id=tenant.id,
        user_id=user.id,
        login_name=login_name or f"{label}-operator-{suffix}",
        display_name=f"{label} 人工补账操作员",
        status="active",
        authz_version=1,
    )
    session.add(member)
    session.flush()

    if permissions:
        role = Role(
            tenant_id=tenant.id,
            name=f"f2102-reconcile-role-{suffix}",
            enabled=True,
        )
        session.add(role)
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant.id,
                    role_id=role.id,
                    permission_code=code,
                )
                for code in permissions
            ]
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
        name=f"F21.02 reconciliation provider {label}",
        secret_ref=None,
        capabilities={"messaging": "unverified"},
        enabled=True,
    )
    session.add(provider)
    session.flush()

    external_number = f"8613{uuid.uuid4().int % 10**9:09d}"
    connection = BusinessConnection(
        tenant_id=tenant.id,
        provider_config_id=provider.id,
        provider="evolution",
        external_business_id=f"f2102-reconcile-{label}-{suffix}",
        external_number_id=f"{external_number}@s.whatsapp.net",
        name=f"F21.02 reconciliation connection {label}",
        note="Synthetic acceptance connection",
        phone_e164=f"+{external_number}",
        status="active",
        authorized_at=now,
        last_checked_at=now,
    )
    session.add(connection)
    session.flush()

    contact = Contact(
        tenant_id=tenant.id,
        phone_e164=f"+86136{uuid.uuid4().int % 10**8:08d}",
        display_name=f"F21.02 补账联系人 {label}",
        tags=[],
        source="provider",
        suppressed=False,
    )
    session.add(contact)
    session.flush()

    conversation = Conversation(
        tenant_id=tenant.id,
        connection_id=connection.id,
        contact_id=contact.id,
        external_chat_id=f"{external_number}@s.whatsapp.net",
        last_message_at=now,
        last_inbound_at=now,
        last_message_seq=2,
        archived=False,
        starred=False,
    )
    session.add(conversation)
    session.flush()

    basis = Message(
        tenant_id=tenant.id,
        conversation_id=conversation.id,
        connection_id=connection.id,
        seq=1,
        direction="inbound",
        kind="text",
        body=f"F21.02 manual reconciliation basis {label}",
        external_message_id=f"wamid.basis.{label}.{uuid.uuid4().hex}",
        occurred_at=now,
    )
    session.add(basis)
    session.flush()

    unknown = Message(
        tenant_id=tenant.id,
        conversation_id=conversation.id,
        connection_id=connection.id,
        seq=2,
        direction="outbound",
        kind="text",
        body=f"F21.02 manual unknown message {label}",
        external_message_id=None,
        occurred_at=now,
        status="unknown",
        client_message_id=str(uuid.uuid4()),
        purpose="service",
        initiator_type="member",
        initiator_id=member.id,
        business_basis_type="inbound_reply",
        business_basis_id=basis.id,
        policy_version="f2102-manual-acceptance",
        recipient_snapshot_ciphertext="synthetic-acceptance-ciphertext",
        intent_hash=uuid.uuid4().hex + uuid.uuid4().hex[:32],
    )
    session.add(unknown)
    session.flush()

    period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    bucket = QuotaBucket(
        tenant_id=tenant.id,
        metric="messages",
        period_start=period_start,
        limit=20,
        reserved=1,
        consumed=0,
    )
    session.add(bucket)
    session.flush()
    session.add(
        QuotaReservation(
            tenant_id=tenant.id,
            metric="messages",
            units=1,
            operation_id=unknown.id,
            period_start=period_start,
            status="reconciliation_required",
            expires_at=now + timedelta(hours=1),
        )
    )
    return {
        "tenant_id": tenant.id,
        "tenant_code": tenant.code,
        "membership_id": member.id,
        "connection_id": connection.id,
        "conversation_id": conversation.id,
        "message_id": unknown.id,
        "message_version": unknown.version,
        "message_body": unknown.body,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2102-manual-seed.json")
    args = parser.parse_args()

    settings = Settings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(settings.database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    keyring = SecretKeyring.from_settings(settings)
    now = _now()
    username = f"f2102-reconcile-{uuid.uuid4().hex[:8]}"
    password = "f2102-reconcile-acceptance-123"
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = User(
        id=user_id,
        email_normalized=f"{username}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(
            secret,
            context=f"user-mfa:{user_id}",
        ),
        disabled=False,
    )
    with db.session() as session:
        session.add(user)
        session.flush()
        primary = _add_tenant_graph(
            session,
            label="a",
            user=user,
            now=now,
            login_name=username,
            permissions=(
                "messages.read",
                "messages.reconcile",
                "connections.read",
            ),
        )
        isolated = _add_tenant_graph(
            session,
            label="b",
            user=user,
            now=now,
        )
        session.commit()

    evidence = {
        "username": username,
        "password": password,
        "totp_secret": secret,
        "evidence_ref": "export-demo-001",
        "primary": primary,
        "isolated": isolated,
    }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": primary["tenant_code"],
                "message_id": primary["message_id"],
                "isolated_message_id": isolated["message_id"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
