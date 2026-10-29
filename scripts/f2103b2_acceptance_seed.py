"""Seed disposable F21.03-B2 Contact privacy erase acceptance data."""

import argparse
import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyotp
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.connections.models import (
    BusinessConnection,
    ConnectionEventInbox,
    ProviderConfig,
)
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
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
from app.modules.keywords.models import (
    KeywordHit,
    KeywordRule,
    KeywordRuleVersion,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _actor(
    keyring: SecretKeyring,
    *,
    tenant_id: str,
    login_name: str,
    password: str,
    codes: tuple[str, ...],
) -> dict:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32() if set(codes) & sec.ADMIN_PERMISSIONS else None
    user = User(
        id=user_id,
        email_normalized=f"{login_name}-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=(
            keyring.encrypt(secret, context=f"user-mfa:{user_id}")
            if secret is not None
            else None
        ),
        disabled=False,
    )
    member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user_id,
        login_name=login_name,
        display_name=login_name,
        status="active",
        authz_version=1,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name=f"{login_name}-{uuid.uuid4().hex[:8]}",
        enabled=True,
    )
    return {
        "user": user,
        "member": member,
        "role": role,
        "codes": codes,
        "totp_secret": secret,
    }


def _file(
    *,
    tenant_id: str,
    member_id: str,
    purpose: str,
    root: Path,
    filename: str,
    content: bytes,
    mime: str,
    expires_at: datetime | None,
) -> tuple[FileRecord, Path]:
    file_id = str(uuid.uuid4())
    storage_key = f"tenants/{tenant_id}/acceptance/{file_id}"
    path = root / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    current = _now()
    return (
        FileRecord(
            tenant_id=tenant_id,
            id=file_id,
            purpose=purpose,
            storage_key=storage_key,
            filename=filename,
            declared_mime=mime,
            detected_mime=mime,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            status="ready",
            upload_token_hash=None,
            upload_expires_at=(
                current + timedelta(minutes=15)
                if purpose == "contact_import"
                else None
            ),
            uploaded_at=current,
            expires_at=expires_at,
            scan_engine="acceptance",
            scan_checked_at=current,
            error_code=None,
            created_by=member_id,
        ),
        path,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2103b2-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    if not (make_url(database_url).database or "").endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)
    root = Path(settings.files_private_dir)

    password = secrets.token_urlsafe(24)
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2103b2"
    other_tenant_code = "acme-f2103b2-other"
    current = _now()

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F21.03-B2 privacy erase acceptance",
                    description="Synthetic Contact erase acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F21.03-B2 isolation tenant",
                    description="Synthetic cross-tenant isolation",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()
        requester = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103b2-requester",
            password=password,
            codes=("privacy.review",),
        )
        approver = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103b2-approver",
            password=password,
            codes=("privacy.review", "privacy.approve"),
        )
        reviewer = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103b2-reviewer",
            password=password,
            codes=("privacy.review", "files.read", "contacts.read"),
        )
        other = _actor(
            keyring,
            tenant_id=other_tenant_id,
            login_name="f2103b2-other",
            password=password,
            codes=("privacy.review", "privacy.approve"),
        )
        actors = (requester, approver, reviewer, other)
        session.add_all([actor["user"] for actor in actors])
        session.flush()
        session.add_all(
            [actor["member"] for actor in actors]
            + [actor["role"] for actor in actors]
        )
        session.flush()
        for actor in actors:
            session.add_all(
                [
                    RolePermission(
                        tenant_id=actor["role"].tenant_id,
                        role_id=actor["role"].id,
                        permission_code=code,
                    )
                    for code in actor["codes"]
                ]
            )
            session.add(
                MemberRole(
                    tenant_id=actor["role"].tenant_id,
                    membership_id=actor["member"].id,
                    role_id=actor["role"].id,
                )
            )

        subject = Contact(
            tenant_id=tenant_id,
            id=str(uuid.uuid4()),
            phone_e164="+8613800138000",
            display_name="F21.03-B2 Privacy Subject",
            tags=["privacy-erase", "acceptance"],
            source="manual",
            suppressed=False,
        )
        other_contact = Contact(
            tenant_id=tenant_id,
            id=str(uuid.uuid4()),
            phone_e164="+8613900000000",
            display_name="F21.03-B2 Keep Contact",
            tags=["keep"],
            source="manual",
            suppressed=False,
        )
        abroad_contact = Contact(
            tenant_id=other_tenant_id,
            id=str(uuid.uuid4()),
            phone_e164="+8613900000001",
            display_name="F21.03-B2 Other Tenant Secret",
            tags=[],
            source="manual",
            suppressed=False,
        )
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name="F21.03-B2 provider",
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        abroad_provider = ProviderConfig(
            tenant_id=other_tenant_id,
            provider="evolution",
            name="F21.03-B2 other provider",
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add_all(
            (subject, other_contact, abroad_contact, provider, abroad_provider)
        )
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"erase-{uuid.uuid4().hex[:10]}",
            name="F21.03-B2 connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        abroad_connection = BusinessConnection(
            tenant_id=other_tenant_id,
            provider_config_id=abroad_provider.id,
            provider="evolution",
            external_business_id=f"abroad-{uuid.uuid4().hex[:10]}",
            name="F21.03-B2 other connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        session.add_all((connection, abroad_connection))
        session.flush()

        identity = ContactIdentity(
            tenant_id=tenant_id,
            contact_id=subject.id,
            identity_type="msisdn",
            external_id="8613800138000",
            first_seen_at=current,
            last_seen_at=current,
        )
        consent = ConsentEvent(
            tenant_id=tenant_id,
            contact_id=subject.id,
            channel="whatsapp",
            purpose="marketing",
            action="withdraw",
            source="synthetic",
            evidence_ref="F21.03-B2 synthetic consent",
            policy_version="privacy-erase-v1",
            occurred_at=current,
        )
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=subject.id,
            external_chat_id="8613800138000@s.whatsapp.net",
            last_message_at=current,
            last_inbound_at=current,
            last_message_seq=2,
            archived=False,
            starred=False,
        )
        keep_conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=other_contact.id,
            external_chat_id="8613900000000@s.whatsapp.net",
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add_all((identity, consent, conversation, keep_conversation))
        session.flush()
        first = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="F21.03-B2 erase this message",
            external_message_id="wamid.f2103b2-1",
            occurred_at=current,
        )
        second = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=2,
            direction="inbound",
            kind="text",
            body="F21.03-B2 erase this second message",
            external_message_id="wamid.f2103b2-2",
            occurred_at=current,
        )
        keep_message = Message(
            tenant_id=tenant_id,
            conversation_id=keep_conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="KEEP THIS CONTACT MESSAGE",
            external_message_id="wamid.f2103b2-keep",
            occurred_at=current,
        )
        session.add_all((first, second, keep_message))
        session.flush()

        rule = KeywordRule(
            tenant_id=tenant_id,
            phrase="erase",
            mode="contains",
            enabled=True,
            rule_version=1,
            created_by=requester["member"].id,
        )
        session.add(rule)
        session.flush()
        session.add(
            KeywordRuleVersion(
                tenant_id=tenant_id,
                rule_id=rule.id,
                rule_version=1,
                phrase="erase",
                mode="contains",
                created_by=requester["member"].id,
            )
        )
        session.flush()
        session.add(
            KeywordHit(
                tenant_id=tenant_id,
                rule_id=rule.id,
                rule_version=1,
                message_id=first.id,
                conversation_id=conversation.id,
                hit_seq=1,
                matched_at=current,
            )
        )

        source_file, source_path = _file(
            tenant_id=tenant_id,
            member_id=requester["member"].id,
            purpose="contact_import",
            root=root,
            filename="contact-import.csv",
            content=b"phone\n+8613800138000\n",
            mime="text/csv",
            expires_at=None,
        )
        export_file, export_path = _file(
            tenant_id=tenant_id,
            member_id=requester["member"].id,
            purpose="export",
            root=root,
            filename="privacy-subject.json",
            content=b'{"subject":"F21.03-B2"}',
            mime="application/json",
            expires_at=current + timedelta(hours=24),
        )
        keep_file, keep_path = _file(
            tenant_id=tenant_id,
            member_id=requester["member"].id,
            purpose="export",
            root=root,
            filename="keep-tenant-export.json",
            content=b'{"keep":true}',
            mime="application/json",
            expires_at=current + timedelta(hours=24),
        )
        session.add_all((source_file, export_file, keep_file))
        session.flush()
        contact_import = ContactImport(
            tenant_id=tenant_id,
            source_kind="csv",
            file_id=source_file.id,
            mapping={"phone": "phone"},
            source_hash="a" * 64,
            config_hash="b" * 64,
            default_region="CN",
            status="completed",
            counts={"valid": 1},
            initiator_member_id=requester["member"].id,
            confirmed_by=requester["member"].id,
        )
        session.add(contact_import)
        session.flush()
        session.add(
            ContactImportRow(
                tenant_id=tenant_id,
                import_id=contact_import.id,
                row_number=1,
                normalized_contact_ref="c" * 64,
                phone_ciphertext="synthetic-envelope",
                display_name="F21.03-B2 Privacy Subject",
                variables={"first_name": "Privacy"},
                disposition="valid",
                selected=True,
                error_codes=[],
                contact_id=subject.id,
            )
        )
        export_job = JobRun(
            tenant_id=tenant_id,
            kind="privacy_export",
            resource_type="privacy_request",
            resource_id=str(uuid.uuid4()),
            initiator_type="member",
            initiator_id=approver["member"].id,
            expected_resource_version=1,
            status="succeeded",
            processed=1,
            succeeded=1,
            failed=0,
            attempt=1,
        )
        keep_export_job = JobRun(
            tenant_id=tenant_id,
            kind="export_generate",
            resource_type="export",
            resource_id=str(uuid.uuid4()),
            initiator_type="member",
            initiator_id=requester["member"].id,
            expected_resource_version=1,
            status="succeeded",
            processed=1,
            succeeded=1,
            failed=0,
            attempt=1,
        )
        session.add_all((export_job, keep_export_job))
        session.flush()
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                job_id=export_job.id,
                dataset="privacy_contact",
                requested_by=requester["member"].id,
                filters={
                    "subject_type": "contact",
                    "subject_id": subject.id,
                },
                fields=["report"],
                file_id=export_file.id,
                expires_at=current + timedelta(hours=24),
            )
        )

        matching_inbox = ConnectionEventInbox(
            tenant_id=tenant_id,
            connection_id=connection.id,
            provider_event="messages.upsert",
            provider_event_at=current,
            dedupe_key="d" * 64,
            payload_hash="e" * 64,
            payload={
                "event": "messages.upsert",
                "data": {
                    "key": {
                        "id": "wamid.f2103b2-1",
                        "remoteJid": "8613800138000@s.whatsapp.net",
                    },
                    "message": {"conversation": "ERASE SECRET BODY"},
                },
            },
            status="processed",
            attempt=1,
            processed_at=current,
        )
        keep_inbox = ConnectionEventInbox(
            tenant_id=tenant_id,
            connection_id=connection.id,
            provider_event="messages.upsert",
            provider_event_at=current,
            dedupe_key="f" * 64,
            payload_hash="1" * 64,
            payload={
                "event": "messages.upsert",
                "data": {
                    "key": {
                        "id": "wamid.f2103b2-keep",
                        "remoteJid": "8613900000000@s.whatsapp.net",
                    },
                    "message": {"conversation": "KEEP BODY"},
                },
            },
            status="processed",
            attempt=1,
            processed_at=current,
        )
        session.add_all((matching_inbox, keep_inbox))
        audit = AuditLog(
            tenant_id=tenant_id,
            actor_id=requester["member"].id,
            actor_type="member",
            action="privacy_request.create",
            resource_type="privacy_request",
            result="success",
            trace_id=str(uuid.uuid4()),
            redacted_diff={"acceptance": True},
        )
        session.add(audit)
        session.commit()

        evidence = {
            "tenant_id": tenant_id,
            "tenant_code": tenant_code,
            "other_tenant_id": other_tenant_id,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "contact_id": subject.id,
            "keep_contact_id": other_contact.id,
            "conversation_id": conversation.id,
            "message_ids": [first.id, second.id],
            "keep_message_id": keep_message.id,
            "source_file_id": source_file.id,
            "source_file_path": str(source_path),
            "export_file_id": export_file.id,
            "export_file_path": str(export_path),
            "keep_file_id": keep_file.id,
            "keep_file_path": str(keep_path),
            "matching_inbox_id": matching_inbox.id,
            "keep_inbox_id": keep_inbox.id,
            "requester_username": requester["member"].login_name,
            "requester_totp_secret": requester["totp_secret"],
            "approver_username": approver["member"].login_name,
            "approver_totp_secret": approver["totp_secret"],
            "reviewer_username": reviewer["member"].login_name,
            "reviewer_totp_secret": reviewer["totp_secret"],
            "other_username": other["member"].login_name,
            "other_totp_secret": other["totp_secret"],
        }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "contact_id": subject.id,
                "source_file_id": source_file.id,
                "export_file_id": export_file.id,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
