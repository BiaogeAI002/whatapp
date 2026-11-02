"""Seed realistic T14-A backup data into an isolated test database."""

import argparse
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)
from app.modules.files.models import FileRecord
from app.modules.identity.models import (
    AuditLog,
    JobRun,
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)
from app.modules.notifications.models import (
    NotificationAttempt,
    NotificationDelivery,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _tenant(
    *,
    suffix: str,
    label: str,
    permissions: tuple[str, ...],
    current: datetime,
) -> dict:
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    return {
        "tenant": Tenant(
            id=tenant_id,
            code=f"t14a-{suffix}-{label}"[:32],
            name=f"T14-A {label.title()} Acceptance",
            status="active",
            timezone="Pacific/Honolulu",
        ),
        "user": User(
            id=user_id,
            email_normalized=f"t14a-{suffix}-{label}@acceptance.invalid",
            password_hash="not-a-login-fixture",
            disabled=False,
            created_at=current,
            updated_at=current,
            version=1,
        ),
        "member": Membership(
            id=member_id,
            tenant_id=tenant_id,
            user_id=user_id,
            login_name=f"t14a-{label}",
            display_name=f"T14-A {label.title()} Operator",
            status="active",
            authz_version=1,
            created_at=current,
            updated_at=current,
            version=1,
        ),
        "role": Role(
            id=role_id,
            tenant_id=tenant_id,
            name=f"T14-A {label} operator",
            enabled=True,
            created_at=current,
            updated_at=current,
            version=1,
        ),
        "permissions": [
            RolePermission(
                tenant_id=tenant_id,
                role_id=role_id,
                permission_code=code,
                created_at=current,
                updated_at=current,
                version=1,
            )
            for code in permissions
        ],
    }


def _tenant_records(
    actor: dict,
    *,
    suffix: str,
    label: str,
    phone: str,
    current: datetime,
) -> dict:
    tenant = actor["tenant"]
    provider = ProviderConfig(
        tenant_id=tenant.id,
        provider="evolution",
        name=f"T14-A {label} provider",
        secret_ref=None,
        capabilities={"messaging": "unverified"},
        enabled=True,
        created_at=current,
        updated_at=current,
        version=1,
    )
    contact = Contact(
        tenant_id=tenant.id,
        phone_e164=phone,
        display_name=f"T14-A {label.title()} Contact",
        tags=["t14a", "backup"],
        source="acceptance",
        suppressed=False,
        created_at=current,
        updated_at=current,
        version=1,
    )
    return {
        "provider": provider,
        "contact": contact,
    }


def _conversation_records(
    actor: dict,
    records: dict,
    *,
    suffix: str,
    label: str,
    phone_digits: str,
    current: datetime,
) -> dict:
    tenant = actor["tenant"]
    provider = records["provider"]
    contact = records["contact"]
    connection_id = str(uuid.uuid4())
    connection = BusinessConnection(
        tenant_id=tenant.id,
        id=connection_id,
        provider_config_id=provider.id,
        provider="evolution",
        external_business_id=f"t14a-{suffix}-{label}",
        external_number_id=f"t14a-{suffix}-{label}-number",
        name=f"T14-A {label} connection",
        phone_e164=None,
        status="active",
        authorized_at=current,
        last_checked_at=current,
        created_at=current,
        updated_at=current,
        version=1,
    )
    identity = ContactIdentity(
        tenant_id=tenant.id,
        id=str(uuid.uuid4()),
        contact_id=contact.id,
        identity_type="msisdn",
        external_id=phone_digits,
        first_seen_at=current,
        last_seen_at=current,
        created_at=current,
        updated_at=current,
        version=1,
    )
    conversation = Conversation(
        tenant_id=tenant.id,
        id=str(uuid.uuid4()),
        connection_id=connection_id,
        contact_id=contact.id,
        external_chat_id=f"{phone_digits}@s.whatsapp.net",
        last_message_at=current,
        last_inbound_at=current,
        last_message_seq=1,
        archived=False,
        starred=label == "primary",
        created_at=current,
        updated_at=current,
        version=1,
    )
    message = Message(
        tenant_id=tenant.id,
        id=str(uuid.uuid4()),
        conversation_id=conversation.id,
        connection_id=connection_id,
        seq=1,
        direction="inbound",
        kind="text",
        body=f"T14-A {label} backup acceptance message",
        external_message_id=f"wamid.t14a.{suffix}.{label}",
        status=None,
        occurred_at=current,
        created_at=current,
        updated_at=current,
        version=1,
    )
    return {
        "connection": connection,
        "identity": identity,
        "conversation": conversation,
        "message": message,
    }


def _notification(
    *,
    tenant_id: str,
    status: str,
    current: datetime,
) -> NotificationDelivery:
    accepted = status == "accepted"
    pending = status == "pending"
    return NotificationDelivery(
        tenant_id=tenant_id,
        kind="member_invitation",
        channel="email",
        recipient_masked=f"{status}@example.invalid",
        template_key="t14a-backup-acceptance",
        payload_ciphertext=None if accepted or status == "unknown" else "sealed",
        payload_expires_at=current + timedelta(hours=1),
        status=status,
        attempt_count=0 if pending else 1,
        next_attempt_at=current if pending else None,
        lease_until=None,
        lease_generation=0,
        provider_id=f"acceptance-{status}" if accepted else None,
        last_error_code="PROVIDER_RESULT_UNKNOWN" if status == "unknown" else None,
        retryable=pending,
        created_at=current,
        updated_at=current,
        version=1,
    )


def _private_file(
    actor: dict,
    *,
    private_dir: Path,
    suffix: str,
    current: datetime,
) -> tuple[FileRecord, bytes]:
    tenant = actor["tenant"]
    member = actor["member"]
    file_id = str(uuid.uuid4())
    content = (
        "name,phone\n" f"T14-A Backup Contact,+8613800{suffix[:4]}\n"
    ).encode()
    storage_key = f"tenants/{tenant.id}/acceptance/{file_id}.csv"
    path = private_dir / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return (
        FileRecord(
            tenant_id=tenant.id,
            id=file_id,
            purpose="contact_import",
            storage_key=storage_key,
            filename="t14a-backup-acceptance.csv",
            declared_mime="text/csv",
            detected_mime="text/csv",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            status="ready",
            upload_token_hash=None,
            upload_expires_at=current + timedelta(hours=1),
            uploaded_at=current,
            expires_at=None,
            scan_engine="t14a-acceptance",
            scan_checked_at=current,
            error_code=None,
            created_by=member.id,
            created_at=current,
            updated_at=current,
            version=1,
        ),
        content,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--private-dir", required=True, type=Path)
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if not database_url or not (make_url(database_url).database or "").endswith(
        "_test"
    ):
        raise SystemExit("isolated _test DATABASE_URL is required")
    if args.private_dir.is_symlink():
        raise SystemExit("private directory must not be a symbolic link")
    args.private_dir.mkdir(parents=True, exist_ok=True)

    current = _now()
    suffix = uuid.uuid4().hex[:8]
    permissions = (
        "conversations.read",
        "messages.read",
        "files.read",
        "jobs.read",
    )
    primary = _tenant(
        suffix=suffix,
        label="primary",
        permissions=permissions,
        current=current,
    )
    secondary = _tenant(
        suffix=suffix,
        label="secondary",
        permissions=permissions,
        current=current,
    )

    with db.session() as session:
        session.add_all(
            [
                primary["tenant"],
                secondary["tenant"],
                primary["user"],
                secondary["user"],
            ]
        )
        session.flush()
        session.add_all(
            [
                primary["member"],
                secondary["member"],
                primary["role"],
                secondary["role"],
            ]
        )
        session.flush()
        for actor in (primary, secondary):
            session.add_all(actor["permissions"])
            session.add(
                MemberRole(
                    tenant_id=actor["tenant"].id,
                    membership_id=actor["member"].id,
                    role_id=actor["role"].id,
                    created_at=current,
                    updated_at=current,
                    version=1,
                )
            )

        primary_records = _tenant_records(
            primary,
            suffix=suffix,
            label="primary",
            phone="+8613800138001",
            current=current,
        )
        secondary_records = _tenant_records(
            secondary,
            suffix=suffix,
            label="secondary",
            phone="+8613900138002",
            current=current,
        )
        session.add_all(
            [
                primary_records["provider"],
                secondary_records["provider"],
                primary_records["contact"],
                secondary_records["contact"],
            ]
        )
        session.flush()
        primary_conversation = _conversation_records(
            primary,
            primary_records,
            suffix=suffix,
            label="primary",
            phone_digits="8613800138001",
            current=current,
        )
        secondary_conversation = _conversation_records(
            secondary,
            secondary_records,
            suffix=suffix,
            label="secondary",
            phone_digits="8613900138002",
            current=current,
        )
        session.add_all(
            [
                primary_conversation["connection"],
                secondary_conversation["connection"],
            ]
        )
        session.flush()
        session.add_all(
            [
                primary_conversation["identity"],
                secondary_conversation["identity"],
                primary_conversation["conversation"],
                secondary_conversation["conversation"],
            ]
        )
        session.flush()
        session.add_all(
            [
                primary_conversation["message"],
                secondary_conversation["message"],
            ]
        )

        file_row, file_content = _private_file(
            primary,
            private_dir=args.private_dir,
            suffix=suffix,
            current=current,
        )
        notifications = {
            status: _notification(
                tenant_id=primary["tenant"].id,
                status=status,
                current=current,
            )
            for status in ("accepted", "pending", "unknown")
        }
        session.add(file_row)
        session.add_all(notifications.values())
        session.flush()
        session.add(
            NotificationAttempt(
                tenant_id=primary["tenant"].id,
                notification_id=notifications["accepted"].id,
                attempt_no=1,
                outcome="accepted",
                provider_id="acceptance-accepted",
                error_code=None,
                trace_id=f"t14a-{suffix}",
                created_at=current,
            )
        )
        job = JobRun(
            tenant_id=primary["tenant"].id,
            kind="notification_delivery",
            resource_type="notification_delivery",
            resource_id=notifications["pending"].id,
            initiator_type="member",
            initiator_id=primary["member"].id,
            expected_resource_version=1,
            processed=0,
            succeeded=0,
            failed=0,
            status="pending",
            attempt=0,
            lease_until=None,
            lease_generation=0,
            next_retry_at=current,
            error_code=None,
            created_at=current,
            updated_at=current,
            version=1,
        )
        session.add(job)
        for actor in (primary, secondary):
            session.add(
                AuditLog(
                    tenant_id=actor["tenant"].id,
                    actor_id=actor["member"].id,
                    actor_type="member",
                    action="t14a.backup.acceptance",
                    resource_type="tenant",
                    resource_id=actor["tenant"].id,
                    result="success",
                    trace_id=f"t14a-{suffix}",
                    redacted_diff={"seed": "t14a"},
                    created_at=current,
                )
            )
        session.commit()

        evidence = {
            "seed_id": suffix,
            "tenants": [
                {
                    "id": actor["tenant"].id,
                    "code": actor["tenant"].code,
                    "member_id": actor["member"].id,
                }
                for actor in (primary, secondary)
            ],
            "conversations": [
                {
                    "tenant_id": actor["tenant"].id,
                    "id": item["conversation"].id,
                    "message_id": item["message"].id,
                }
                for actor, item in (
                    (primary, primary_conversation),
                    (secondary, secondary_conversation),
                )
            ],
            "private_file": {
                "id": file_row.id,
                "storage_key": file_row.storage_key,
                "size": len(file_content),
                "sha256": hashlib.sha256(file_content).hexdigest(),
            },
            "notifications": {
                status: {"id": row.id, "status": row.status}
                for status, row in notifications.items()
            },
            "job": {"id": job.id, "status": job.status},
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    main()
