"""F21.03-B1 bounded Contact privacy export report."""

import json
import uuid
from datetime import UTC, datetime

import pytest

from app import db
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)
from app.modules.identity.services.common import ServiceError
from app.modules.keywords.models import (
    KeywordHit,
    KeywordRule,
    KeywordRuleVersion,
)
from app.modules.privacy import export_data
from app.modules.privacy.export_data import build_contact_privacy_export


def _at(day: int = 1) -> datetime:
    return datetime(2026, 10, day, 12, 0, tzinfo=UTC).replace(tzinfo=None)


@pytest.fixture()
def privacy_export_subject(privacy_setup):
    setup = privacy_setup
    tenant_id = setup["tenant"]["id"]
    other_tenant_id = setup["other_tenant"]["id"]
    member_id = setup["requester"]["member_id"]

    with db.session() as session:
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name="Privacy export provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        other_provider = ProviderConfig(
            tenant_id=other_tenant_id,
            provider="evolution",
            name="Other provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add_all((provider, other_provider))
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"instance-{uuid.uuid4().hex[:10]}",
            name="Privacy export connection",
            status="active",
            authorized_at=_at(),
            last_checked_at=_at(),
        )
        other_connection = BusinessConnection(
            tenant_id=other_tenant_id,
            provider_config_id=other_provider.id,
            provider="evolution",
            external_business_id=f"other-{uuid.uuid4().hex[:10]}",
            name="Other connection",
            status="active",
            authorized_at=_at(),
            last_checked_at=_at(),
        )
        session.add_all((connection, other_connection))
        session.flush()

        identity = ContactIdentity(
            tenant_id=tenant_id,
            contact_id=setup["contact_id"],
            identity_type="msisdn",
            external_id="8613800138000",
            first_seen_at=_at(),
            last_seen_at=_at(2),
        )
        consent = ConsentEvent(
            tenant_id=tenant_id,
            contact_id=setup["contact_id"],
            channel="whatsapp",
            purpose="service",
            action="grant",
            source="synthetic",
            evidence_ref="synthetic-evidence",
            policy_version="privacy-v1",
            occurred_at=_at(),
        )
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=setup["contact_id"],
            external_chat_id="8613800138000@s.whatsapp.net",
            last_message_at=_at(2),
            last_inbound_at=_at(2),
            last_message_seq=2,
            archived=False,
            starred=True,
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
            body="Hello privacy export",
            external_message_id="wamid.privacy-1",
            occurred_at=_at(),
        )
        second = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=2,
            direction="inbound",
            kind="text",
            body="Second message",
            external_message_id="wamid.privacy-2",
            occurred_at=_at(2),
        )
        session.add_all((first, second))
        session.flush()

        rule = KeywordRule(
            tenant_id=tenant_id,
            phrase="privacy",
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
            phrase="privacy",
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
                message_id=first.id,
                conversation_id=conversation.id,
                hit_seq=1,
                matched_at=_at(),
            )
        )

        other_contact = Contact(
            tenant_id=other_tenant_id,
            phone_e164="+8613900000000",
            display_name="Other contact must stay private",
            source="provider",
            suppressed=False,
        )
        session.add(other_contact)
        session.flush()
        other_conversation = Conversation(
            tenant_id=other_tenant_id,
            connection_id=other_connection.id,
            contact_id=other_contact.id,
            external_chat_id="8613900000000@s.whatsapp.net",
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add(other_conversation)
        session.flush()
        session.add(
            Message(
                tenant_id=other_tenant_id,
                conversation_id=other_conversation.id,
                connection_id=other_connection.id,
                seq=1,
                direction="inbound",
                kind="text",
                body="OTHER TENANT SECRET",
                external_message_id="wamid.other-secret",
                occurred_at=_at(),
            )
        )
        session.commit()

    return {
        **setup,
        "conversation_id": conversation.id,
        "message_ids": [first.id, second.id],
        "identity_id": identity.id,
        "consent_id": consent.id,
        "rule_id": rule.id,
    }


def test_report_contains_only_subject_data_and_whitelisted_internal_fields(
    privacy_export_subject,
    monkeypatch,
):
    monkeypatch.setattr(export_data, "now", lambda: _at(3))
    with db.session() as session:
        content, counts = build_contact_privacy_export(
            session,
            privacy_export_subject["tenant"]["id"],
            privacy_export_subject["contact_id"],
        )

    report = json.loads(content)
    assert report["schema_version"] == "contact-privacy-export-v1"
    assert report["tenant_code"] == privacy_export_subject["tenant"]["code"]
    assert report["subject"]["phone_e164"] == "+8613800138000"
    assert report["subject"]["display_name"] == "Privacy Subject"
    assert report["identities"][0]["external_id"] == "8613800138000"
    assert report["consents"][0]["evidence_ref"] == "synthetic-evidence"
    assert report["conversations"][0]["starred"] is True
    assert [item["body"] for item in report["messages"]] == [
        "Hello privacy export",
        "Second message",
    ]
    assert report["keyword_hits"][0]["phrase"] == "privacy"
    assert counts == {
        "identities": 1,
        "consents": 1,
        "conversations": 1,
        "messages": 2,
        "keyword_hits": 1,
    }
    serialized = content.decode()
    assert "OTHER TENANT SECRET" not in serialized
    assert "Other contact must stay private" not in serialized
    assert "recipient_snapshot_ciphertext" not in serialized
    assert "authz_version" not in serialized
    assert "token_hash" not in serialized


def test_report_is_deterministic_for_a_fixed_generation_time(
    privacy_export_subject,
    monkeypatch,
):
    monkeypatch.setattr(export_data, "now", lambda: _at(3))
    with db.session() as session:
        first, _ = build_contact_privacy_export(
            session,
            privacy_export_subject["tenant"]["id"],
            privacy_export_subject["contact_id"],
        )
        second, _ = build_contact_privacy_export(
            session,
            privacy_export_subject["tenant"]["id"],
            privacy_export_subject["contact_id"],
        )
    assert first == second


def test_report_fails_instead_of_truncating_when_bounded(
    privacy_export_subject,
    monkeypatch,
):
    monkeypatch.setattr(export_data, "_MAX_MESSAGES", 1)
    with db.session() as session:
        with pytest.raises(ServiceError) as caught:
            build_contact_privacy_export(
                session,
                privacy_export_subject["tenant"]["id"],
                privacy_export_subject["contact_id"],
            )
    assert caught.value.code == "PRIVACY_EXPORT_TOO_LARGE"
    assert caught.value.status_code == 409


def test_report_rejects_unknown_contact(privacy_setup):
    with db.session() as session:
        with pytest.raises(ServiceError) as caught:
            build_contact_privacy_export(
                session,
                privacy_setup["tenant"]["id"],
                str(uuid.uuid4()),
            )
    assert caught.value.code == "PRIVACY_EXPORT_SUBJECT_UNAVAILABLE"
    assert caught.value.status_code == 409
