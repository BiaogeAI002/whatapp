"""F21.03-B2 tenant-bound Contact erase preflight."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app import db
from app.modules.connections.models import (
    BusinessConnection,
    ConnectionEventInbox,
    ProviderConfig,
)
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    ContactIdentity,
    Conversation,
    Message,
)
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError
from app.modules.privacy.erase_data import (
    EraseFileCandidate,
    _enforce_file_limit,
    preflight_contact_erase,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_domain(privacy_setup) -> dict:
    tenant_id = privacy_setup["tenant"]["id"]
    contact_id = privacy_setup["contact_id"]
    now = _now()
    with db.session() as session:
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name=f"erase-provider-{uuid.uuid4().hex[:8]}",
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add(provider)
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"erase-{uuid.uuid4().hex[:8]}",
            name="erase connection",
            status="active",
            authorized_at=now,
            last_checked_at=now,
        )
        session.add(connection)
        session.flush()
        identity = ContactIdentity(
            tenant_id=tenant_id,
            contact_id=contact_id,
            identity_type="msisdn",
            external_id="8613800138000",
            first_seen_at=now,
            last_seen_at=now,
        )
        consent = ConsentEvent(
            tenant_id=tenant_id,
            contact_id=contact_id,
            channel="whatsapp",
            purpose="marketing",
            action="grant",
            source="synthetic",
            evidence_ref="erase-preflight",
            policy_version="v1",
            occurred_at=now,
        )
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=contact_id,
            external_chat_id="8613800138000@s.whatsapp.net",
            last_message_seq=2,
            archived=False,
            starred=False,
        )
        session.add_all((identity, consent, conversation))
        session.flush()
        first = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="first",
            external_message_id="wamid.erase.1",
            occurred_at=now,
        )
        second = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=2,
            direction="inbound",
            kind="text",
            body="second",
            external_message_id="wamid.erase.2",
            occurred_at=now,
        )
        session.add_all((first, second))
        session.commit()
        return {
            "provider_id": provider.id,
            "connection_id": connection.id,
            "conversation_id": conversation.id,
            "message_ids": [first.id, second.id],
        }


def test_preflight_counts_subject_domain_and_ignores_other_tenant(
    privacy_setup,
):
    seeded = _seed_domain(privacy_setup)
    tenant_id = privacy_setup["tenant"]["id"]
    with db.session() as session:
        plan = preflight_contact_erase(
            session,
            tenant_id,
            privacy_setup["contact_id"],
        )
    assert plan.conversation_ids == (seeded["conversation_id"],)
    assert set(plan.message_ids) == set(seeded["message_ids"])
    assert plan.counts == {
        "consents": 1,
        "conversations": 1,
        "files": 0,
        "identities": 1,
        "import_rows": 0,
        "keyword_hits": 0,
        "messages": 2,
    }

    with db.session() as session, pytest.raises(
        ServiceError,
        match="主体不存在",
    ) as error:
        preflight_contact_erase(
            session,
            privacy_setup["other_tenant"]["id"],
            privacy_setup["contact_id"],
        )
    assert error.value.code == "PRIVACY_ERASE_SUBJECT_UNAVAILABLE"
    assert error.value.status_code == 404


def test_preflight_rejects_active_import(privacy_setup):
    _seed_domain(privacy_setup)
    tenant_id = privacy_setup["tenant"]["id"]
    with db.session() as session:
        contact_import = ContactImport(
            tenant_id=tenant_id,
            source_kind="manual",
            file_id=None,
            mapping=None,
            source_hash="a" * 64,
            config_hash="b" * 64,
            default_region="CN",
            status="processing",
            counts={"valid": 1},
            initiator_member_id=privacy_setup["requester"]["member_id"],
        )
        session.add(contact_import)
        session.flush()
        session.add(
            ContactImportRow(
                tenant_id=tenant_id,
                import_id=contact_import.id,
                row_number=1,
                normalized_contact_ref="c" * 64,
                phone_ciphertext="envelope",
                display_name="Subject",
                variables={"first_name": "Subject"},
                disposition="valid",
                selected=True,
                error_codes=[],
                contact_id=privacy_setup["contact_id"],
            )
        )
        session.commit()

    with db.session() as session, pytest.raises(
        ServiceError,
        match="Import",
    ) as error:
        preflight_contact_erase(session, tenant_id, privacy_setup["contact_id"])
    assert error.value.code == "PRIVACY_ERASE_ACTIVITY_CONFLICT"


def test_preflight_rejects_unknown_outbound_and_non_text(privacy_setup):
    seeded = _seed_domain(privacy_setup)
    tenant_id = privacy_setup["tenant"]["id"]
    now = _now()
    with db.session() as session:
        first = session.get(Message, (tenant_id, seeded["message_ids"][0]))
        assert first is not None
        outbound = Message(
            tenant_id=tenant_id,
            conversation_id=seeded["conversation_id"],
            connection_id=seeded["connection_id"],
            seq=3,
            direction="outbound",
            kind="text",
            body="outbound",
            client_message_id=str(uuid.uuid4()),
            purpose="service",
            initiator_type="member",
            initiator_id=privacy_setup["requester"]["member_id"],
            business_basis_type="inbound_reply",
            business_basis_id=first.id,
            policy_version="v1",
            recipient_snapshot_ciphertext="ciphertext",
            intent_hash="d" * 64,
            status="unknown",
            occurred_at=now,
        )
        session.add(outbound)
        session.commit()

    with db.session() as session, pytest.raises(
        ServiceError,
        match="外发",
    ) as error:
        preflight_contact_erase(session, tenant_id, privacy_setup["contact_id"])
    assert error.value.code == "PRIVACY_ERASE_DELIVERY_PENDING"

    with db.session() as session:
        session.delete(session.get(Message, (tenant_id, outbound.id)))
        media = session.get(Message, (tenant_id, seeded["message_ids"][1]))
        assert media is not None
        media.kind = "media"
        session.commit()

    with db.session() as session, pytest.raises(
        ServiceError,
        match="媒体",
    ) as error:
        preflight_contact_erase(session, tenant_id, privacy_setup["contact_id"])
    assert error.value.code == "PRIVACY_ERASE_ACTIVITY_CONFLICT"


def test_preflight_collects_export_import_and_exact_inbox_files(privacy_setup):
    seeded = _seed_domain(privacy_setup)
    tenant_id = privacy_setup["tenant"]["id"]
    now = _now()
    with db.session() as session:
        export_job = JobRun(
            tenant_id=tenant_id,
            kind="privacy_export",
            resource_type="privacy_request",
            resource_id=str(uuid.uuid4()),
            initiator_type="member",
            initiator_id=privacy_setup["approver"]["member_id"],
            expected_resource_version=1,
            status="succeeded",
            processed=1,
            succeeded=1,
            failed=0,
            attempt=1,
        )
        session.add(export_job)
        session.flush()
        export_file = FileRecord(
            tenant_id=tenant_id,
            purpose="export",
            storage_key=f"tenants/{tenant_id}/exports/{uuid.uuid4()}.json",
            filename="privacy.json",
            declared_mime="application/json",
            detected_mime="application/json",
            size_bytes=2,
            sha256="e" * 64,
            status="ready",
            upload_token_hash=None,
            upload_expires_at=None,
            uploaded_at=now,
            expires_at=now + timedelta(hours=24),
            scan_engine="test",
            scan_checked_at=now,
            error_code=None,
            created_by=privacy_setup["requester"]["member_id"],
        )
        import_file = FileRecord(
            tenant_id=tenant_id,
            purpose="contact_import",
            storage_key=f"tenants/{tenant_id}/quarantine/{uuid.uuid4()}",
            filename="contacts.csv",
            declared_mime="text/csv",
            detected_mime="text/csv",
            size_bytes=2,
            sha256="f" * 64,
            status="ready",
            upload_token_hash=None,
            upload_expires_at=now + timedelta(minutes=15),
            uploaded_at=now,
            expires_at=None,
            scan_engine="test",
            scan_checked_at=now,
            error_code=None,
            created_by=privacy_setup["requester"]["member_id"],
        )
        session.add_all((export_file, import_file))
        session.flush()
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                job_id=export_job.id,
                dataset="privacy_contact",
                requested_by=privacy_setup["requester"]["member_id"],
                filters={
                    "subject_type": "contact",
                    "subject_id": privacy_setup["contact_id"],
                },
                fields=["report"],
                file_id=export_file.id,
                expires_at=now + timedelta(hours=24),
            )
        )
        contact_import = ContactImport(
            tenant_id=tenant_id,
            source_kind="csv",
            file_id=import_file.id,
            mapping={"phone": "phone"},
            source_hash="1" * 64,
            config_hash="2" * 64,
            default_region="CN",
            status="completed",
            counts={"valid": 1},
            initiator_member_id=privacy_setup["requester"]["member_id"],
        )
        session.add(contact_import)
        session.flush()
        session.add(
            ContactImportRow(
                tenant_id=tenant_id,
                import_id=contact_import.id,
                row_number=1,
                normalized_contact_ref="3" * 64,
                phone_ciphertext="envelope",
                display_name="Subject",
                variables={"first_name": "Subject"},
                disposition="valid",
                selected=True,
                error_codes=[],
                contact_id=privacy_setup["contact_id"],
            )
        )
        matching_event = ConnectionEventInbox(
            tenant_id=tenant_id,
            connection_id=seeded["connection_id"],
            provider_event="messages.upsert",
            provider_event_at=now,
            dedupe_key="4" * 64,
            payload_hash="5" * 64,
            payload={
                "event": "messages.upsert",
                "data": {
                    "key": {
                        "id": "wamid.erase.1",
                        "remoteJid": "8613800138000@s.whatsapp.net",
                    }
                },
            },
            status="processed",
            attempt=1,
            processed_at=now,
        )
        other_event = ConnectionEventInbox(
            tenant_id=tenant_id,
            connection_id=seeded["connection_id"],
            provider_event="messages.upsert",
            provider_event_at=now,
            dedupe_key="6" * 64,
            payload_hash="7" * 64,
            payload={
                "event": "messages.upsert",
                "data": {
                    "key": {
                        "id": "wamid.other",
                        "remoteJid": "8613900000000@s.whatsapp.net",
                    }
                },
            },
            status="processed",
            attempt=1,
            processed_at=now,
        )
        session.add_all((matching_event, other_event))
        session.commit()
        export_file_id = export_file.id
        import_file_id = import_file.id
        matching_event_id = matching_event.id

    with db.session() as session:
        plan = preflight_contact_erase(
            session,
            tenant_id,
            privacy_setup["contact_id"],
        )
    assert set(plan.files) == {
        EraseFileCandidate(export_file_id, "privacy_export"),
        EraseFileCandidate(import_file_id, "import_source"),
    }
    assert plan.inbox_event_ids == (matching_event_id,)
    assert plan.import_ids


def test_file_limit_is_checked_before_any_delete():
    candidates = tuple(
        EraseFileCandidate(str(uuid.uuid4()), "privacy_export")
        for _ in range(201)
    )
    with pytest.raises(ServiceError) as error:
        _enforce_file_limit(candidates)
    assert error.value.code == "PRIVACY_ERASE_FILE_LIMIT"
