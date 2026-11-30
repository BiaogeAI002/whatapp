"""F21.03-B2 Contact database erase and PII scrubbing."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app import db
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
    ConversationAssignment,
    ConversationRead,
    DeliveryAttempt,
    Message,
    MessagePolicyCheck,
    MessageReceipt,
    MessageReconciliationRecord,
)
from app.modules.identity.models import AuditLog, JobRun
from app.modules.keywords.models import (
    KeywordHit,
    KeywordRule,
    KeywordRuleVersion,
)
from app.modules.privacy.erase_data import preflight_contact_erase
from app.modules.privacy.erase_database import erase_contact_database
from app.modules.privacy.models import PrivacyRequest
from app.modules.translations.models import TranslationJob
from app.workers import translation_worker


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_database_erase(privacy_setup) -> dict:
    tenant_id = privacy_setup["tenant"]["id"]
    contact_id = privacy_setup["contact_id"]
    member_id = privacy_setup["requester"]["member_id"]
    now = _now()
    with db.session() as session:
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name=f"erase-db-provider-{uuid.uuid4().hex[:8]}",
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        other_contact = Contact(
            tenant_id=tenant_id,
            phone_e164="+8613900000000",
            display_name="Other Subject",
            tags=[],
            source="manual",
            suppressed=False,
        )
        session.add_all((provider, other_contact))
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"erase-db-{uuid.uuid4().hex[:8]}",
            name="erase database connection",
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
            evidence_ref="erase-database",
            policy_version="v1",
            occurred_at=now,
        )
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=contact_id,
            external_chat_id="8613800138000@s.whatsapp.net",
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        other_conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=other_contact.id,
            external_chat_id="8613900000000@s.whatsapp.net",
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add_all(
            (identity, consent, conversation, other_conversation)
        )
        session.flush()
        message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="erase this body",
            external_message_id="wamid.erase.db",
            occurred_at=now,
        )
        other_message = Message(
            tenant_id=tenant_id,
            conversation_id=other_conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="keep this body",
            external_message_id="wamid.keep.db",
            occurred_at=now,
        )
        session.add_all((message, other_message))
        session.flush()
        translation_id = str(uuid.uuid4())
        translation_job = JobRun(
            tenant_id=tenant_id,
            id=str(uuid.uuid4()),
            kind="translation",
            resource_type="translation",
            resource_id=translation_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=0,
            status="pending",
            attempt=0,
        )
        session.add(translation_job)
        session.flush()
        session.add(
            TranslationJob(
                tenant_id=tenant_id,
                id=translation_id,
                job_id=translation_job.id,
                message_id=message.id,
                source_channel="whatsapp",
                target_locale="en",
                source_text="erase this body",
                provider="mock",
                status="pending",
                requested_by=member_id,
            )
        )
        session.flush()
        rule = KeywordRule(
            tenant_id=tenant_id,
            phrase="erase",
            mode="contains",
            enabled=True,
            rule_version=1,
            created_by=member_id,
        )
        session.add(rule)
        session.flush()
        rule_version = KeywordRuleVersion(
            tenant_id=tenant_id,
            rule_id=rule.id,
            rule_version=1,
            phrase="erase",
            mode="contains",
            created_by=member_id,
        )
        session.add(rule_version)
        session.flush()
        session.add(
            KeywordHit(
                tenant_id=tenant_id,
                rule_id=rule.id,
                rule_version=1,
                message_id=message.id,
                conversation_id=conversation.id,
                hit_seq=1,
                matched_at=now,
            )
        )
        session.add_all(
            (
                MessagePolicyCheck(
                    tenant_id=tenant_id,
                    message_id=message.id,
                    attempt_number=1,
                    checked_at=now,
                    initiator_authz_version=1,
                    policy_version="v1",
                    business_basis_id=message.id,
                    consent_event_id=None,
                    decision="allow",
                    reason_code="allowed",
                ),
                DeliveryAttempt(
                    tenant_id=tenant_id,
                    message_id=message.id,
                    attempt=1,
                    dispatch_generation=1,
                    outcome="accepted",
                    rejection_retryable=False,
                    external_id="wamid.erase.db",
                    error_code=None,
                    next_retry_at=None,
                    started_at=now,
                    finished_at=now,
                ),
                MessageReceipt(
                    tenant_id=tenant_id,
                    connection_id=connection.id,
                    message_id=message.id,
                    provider_event_id="event.erase.bound",
                    external_message_id="wamid.erase.db",
                    correlation_ref=None,
                    status="delivered",
                    occurred_at=now,
                    matched_at=now,
                ),
                MessageReceipt(
                    tenant_id=tenant_id,
                    connection_id=connection.id,
                    message_id=None,
                    provider_event_id="event.erase.unbound",
                    external_message_id="wamid.erase.db",
                    correlation_ref=None,
                    status="read",
                    occurred_at=now,
                    matched_at=None,
                ),
                ConversationAssignment(
                    tenant_id=tenant_id,
                    conversation_id=conversation.id,
                    membership_id=member_id,
                    assigned_at=now,
                ),
                ConversationRead(
                    tenant_id=tenant_id,
                    conversation_id=conversation.id,
                    membership_id=member_id,
                    last_read_seq=1,
                ),
                MessageReconciliationRecord(
                    tenant_id=tenant_id,
                    message_id=message.id,
                    actor_membership_id=member_id,
                    target_status="delivered",
                    evidence_kind="support_ticket",
                    evidence_ref="ticket-erase-database-1",
                    observed_at=now,
                    request_hash="9" * 64,
                ),
            )
        )
        contact_import = ContactImport(
            tenant_id=tenant_id,
            source_kind="manual",
            file_id=None,
            mapping=None,
            source_hash="a" * 64,
            config_hash="b" * 64,
            default_region="CN",
            status="completed",
            counts={"valid": 1},
            initiator_member_id=member_id,
        )
        session.add(contact_import)
        session.flush()
        import_row = ContactImportRow(
            tenant_id=tenant_id,
            import_id=contact_import.id,
            row_number=1,
            normalized_contact_ref="c" * 64,
            phone_ciphertext="phone-envelope",
            display_name="Erase Subject",
            variables={"first_name": "Erase"},
            disposition="valid",
            selected=True,
            error_codes=[],
            contact_id=contact_id,
        )
        matching_inbox = ConnectionEventInbox(
            tenant_id=tenant_id,
            connection_id=connection.id,
            provider_event="messages.upsert",
            provider_event_at=now,
            dedupe_key="d" * 64,
            payload_hash="e" * 64,
            payload={
                "event": "messages.upsert",
                "data": {
                    "key": {
                        "id": "wamid.erase.db",
                        "remoteJid": "8613800138000@s.whatsapp.net",
                    },
                    "message": {"conversation": "erase this body"},
                },
            },
            status="processed",
            attempt=1,
            processed_at=now,
        )
        other_inbox = ConnectionEventInbox(
            tenant_id=tenant_id,
            connection_id=connection.id,
            provider_event="messages.upsert",
            provider_event_at=now,
            dedupe_key="f" * 64,
            payload_hash="1" * 64,
            payload={
                "event": "messages.upsert",
                "data": {
                    "key": {
                        "id": "wamid.keep.db",
                        "remoteJid": "8613900000000@s.whatsapp.net",
                    }
                },
            },
            status="processed",
            attempt=1,
            processed_at=now,
        )
        privacy_request = PrivacyRequest(
            tenant_id=tenant_id,
            subject_type="contact",
            subject_id=contact_id,
            action="erase",
            reason="contains synthetic personal detail",
            decision="pending",
            requested_by=privacy_setup["requester"]["member_id"],
            job_id=None,
            decided_by=None,
            decided_at=None,
            decision_reason=None,
        )
        session.add(privacy_request)
        session.flush()
        audit = AuditLog(
            tenant_id=tenant_id,
            actor_id=member_id,
            actor_type="member",
            action="privacy_request.approve",
            resource_type="privacy_request",
            resource_id=privacy_request.id,
            result="success",
            trace_id=str(uuid.uuid4()),
            redacted_diff={"decision": "approved"},
        )
        session.add_all(
            (
                import_row,
                matching_inbox,
                other_inbox,
                audit,
            )
        )
        session.commit()
        return {
            "conversation_id": conversation.id,
            "other_conversation_id": other_conversation.id,
            "message_id": message.id,
            "other_message_id": other_message.id,
            "import_row_id": import_row.id,
            "matching_inbox_id": matching_inbox.id,
            "other_inbox_id": other_inbox.id,
            "translation_id": translation_id,
            "translation_job_run_id": translation_job.id,
            "privacy_request_id": privacy_request.id,
            "audit_id": audit.id,
            "other_contact_id": other_contact.id,
        }


def test_database_erase_removes_content_and_keeps_only_non_pii_facts(
    privacy_setup,
):
    seeded = _seed_database_erase(privacy_setup)
    tenant_id = privacy_setup["tenant"]["id"]
    contact_id = privacy_setup["contact_id"]
    with db.session() as session:
        plan = preflight_contact_erase(session, tenant_id, contact_id)
        counts = erase_contact_database(session, plan)
        session.commit()

    assert counts == {
        "consents": 1,
        "conversations": 1,
        "identities": 1,
        "import_rows": 1,
        "inbox_events": 1,
        "keyword_hits": 1,
        "message_reconciliation_records": 1,
        "messages": 1,
        "translations": 1,
        "translation_job_runs": 1,
        "privacy_requests": 1,
    }

    with db.session() as session:
        contact = session.get(Contact, (tenant_id, contact_id))
        assert contact is not None
        assert contact.phone_e164 is None
        assert contact.display_name is None
        assert contact.tags == []
        assert contact.source == "privacy_erase"
        assert contact.suppressed is True
        assert contact.erased_at is not None
        for model, key in (
            (ContactIdentity, contact_id),
            (Conversation, seeded["conversation_id"]),
            (Message, seeded["message_id"]),
            (TranslationJob, seeded["translation_id"]),
        ):
            if model is Conversation:
                assert session.get(model, (tenant_id, key)) is None
            elif model is ContactIdentity:
                assert (
                    session.execute(
                        select(model).where(
                            model.tenant_id == tenant_id,
                            model.contact_id == contact_id,
                        )
                    ).first()
                    is None
                )
            else:
                assert session.get(model, (tenant_id, key)) is None
        assert session.get(
            Message,
            (tenant_id, seeded["other_message_id"]),
        ) is not None
        assert session.get(
            Conversation,
            (tenant_id, seeded["other_conversation_id"]),
        ) is not None
        assert session.get(
            Contact,
            (tenant_id, seeded["other_contact_id"]),
        ) is not None

        import_row = session.get(
            ContactImportRow,
            (tenant_id, seeded["import_row_id"]),
        )
        assert import_row is not None
        assert import_row.normalized_contact_ref is None
        assert import_row.phone_ciphertext is None
        assert import_row.display_name is None
        assert import_row.variables == {}

        matching_inbox = session.get(
            ConnectionEventInbox,
            (tenant_id, seeded["matching_inbox_id"]),
        )
        other_inbox = session.get(
            ConnectionEventInbox,
            (tenant_id, seeded["other_inbox_id"]),
        )
        assert matching_inbox is not None
        assert matching_inbox.payload == {"redacted": "privacy_erase-v1"}
        assert other_inbox is not None
        assert other_inbox.payload["data"]["key"]["id"] == "wamid.keep.db"

        privacy_request = session.get(
            PrivacyRequest,
            (tenant_id, seeded["privacy_request_id"]),
        )
        assert privacy_request is not None
        assert privacy_request.reason == "[redacted after privacy erase]"
        assert session.get(
            AuditLog,
            (seeded["audit_id"], tenant_id),
        ) is not None


def test_pending_translation_erase_closes_jobrun_and_worker_moves_on(
    privacy_setup, db_engine, monkeypatch
):
    seeded = _seed_database_erase(privacy_setup)
    tenant_id = privacy_setup["tenant"]["id"]
    member_id = privacy_setup["requester"]["member_id"]
    with db.session() as session:
        plan = preflight_contact_erase(session, tenant_id, privacy_setup["contact_id"])
        counts = erase_contact_database(session, plan)
        session.commit()
    assert counts["translations"] == 1
    assert counts["translation_job_runs"] == 1

    with db.session() as session:
        orphan = session.get(
            JobRun,
            (tenant_id, seeded["translation_job_run_id"]),
        )
        assert orphan is not None
        assert orphan.status == "failed"
        assert orphan.error_code == "RESOURCE_ERASED"
        assert orphan.status not in ("pending", "running")

    # 擦除后新建一条正常翻译：worker 必须能领到，而不是卡在已擦除的队首。
    next_translation_id = str(uuid.uuid4())
    next_job_id = str(uuid.uuid4())
    with db.session() as session:
        session.add(
            JobRun(
                tenant_id=tenant_id,
                id=next_job_id,
                kind="translation",
                resource_type="translation",
                resource_id=next_translation_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=0,
                status="pending",
                attempt=0,
            )
        )
        session.add(
            TranslationJob(
                tenant_id=tenant_id,
                id=next_translation_id,
                job_id=next_job_id,
                message_id=seeded["other_message_id"],
                source_channel="whatsapp",
                target_locale="en",
                source_text="keep this body",
                provider="mock",
                status="pending",
                requested_by=member_id,
            )
        )
        session.commit()

    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    assert translation_worker.run_once() is True
    with db.session() as session:
        moved = session.get(
            TranslationJob,
            (tenant_id, next_translation_id),
        )
        assert moved is not None and moved.status == "succeeded"
        claimed = session.get(JobRun, (tenant_id, next_job_id))
        assert claimed is not None and claimed.status == "succeeded"
