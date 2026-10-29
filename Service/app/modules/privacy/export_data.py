"""Build the bounded data-subject report for an approved Contact export."""

import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)
from app.modules.identity.models import Tenant
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.keywords.models import KeywordHit, KeywordRuleVersion

_SCHEMA_VERSION = "contact-privacy-export-v1"
_MAX_CONVERSATIONS = 1_000
_MAX_MESSAGES = 10_000
_MAX_KEYWORD_HITS = 10_000
_MAX_EXPORT_BYTES = 10 * 1024 * 1024


def _too_large(message: str) -> ServiceError:
    return ServiceError(
        "PRIVACY_EXPORT_TOO_LARGE",
        message,
        status_code=409,
    )


def _count_for_conversations(
    session: Session,
    model: Any,
    tenant_id: str,
    conversation_ids: Any,
    *,
    extra_condition: Any | None = None,
) -> int:
    statement = select(func.count(model.id)).where(
        model.tenant_id == tenant_id,
        model.conversation_id.in_(conversation_ids),
    )
    if extra_condition is not None:
        statement = statement.where(extra_condition)
    return int(session.execute(statement).scalar_one())


def build_contact_privacy_export(
    session: Session,
    tenant_id: str,
    contact_id: str,
) -> tuple[bytes, dict[str, int]]:
    """Return the subject report without crossing tenant or Contact boundaries."""

    contact = session.execute(
        select(Contact).where(
            Contact.tenant_id == tenant_id,
            Contact.id == contact_id,
        )
    ).scalar_one_or_none()
    tenant = session.get(Tenant, tenant_id)
    if contact is None or contact.erased_at is not None or tenant is None:
        raise ServiceError(
            "PRIVACY_EXPORT_SUBJECT_UNAVAILABLE",
            "隐私主体不存在或已经擦除",
            status_code=409,
        )

    conversation_ids = select(Conversation.id).where(
        Conversation.tenant_id == tenant_id,
        Conversation.contact_id == contact_id,
    )
    conversation_count = int(
        session.execute(
            select(func.count(Conversation.id)).where(
                Conversation.tenant_id == tenant_id,
                Conversation.contact_id == contact_id,
            )
        ).scalar_one()
    )
    if conversation_count > _MAX_CONVERSATIONS:
        raise _too_large("隐私导出会话超过 1000 条")

    message_condition = Message.kind == "text"
    message_count = _count_for_conversations(
        session,
        Message,
        tenant_id,
        conversation_ids,
        extra_condition=message_condition,
    )
    if message_count > _MAX_MESSAGES:
        raise _too_large("隐私导出消息超过 10000 条")

    message_ids = select(Message.id).where(
        Message.tenant_id == tenant_id,
        Message.conversation_id.in_(conversation_ids),
        message_condition,
    )
    keyword_hit_count = int(
        session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == tenant_id,
                KeywordHit.message_id.in_(message_ids),
            )
        ).scalar_one()
    )
    if keyword_hit_count > _MAX_KEYWORD_HITS:
        raise _too_large("隐私导出关键词命中超过 10000 条")

    identities = list(
        session.scalars(
            select(ContactIdentity)
            .where(
                ContactIdentity.tenant_id == tenant_id,
                ContactIdentity.contact_id == contact_id,
            )
            .order_by(ContactIdentity.first_seen_at, ContactIdentity.id)
        )
    )
    consents = list(
        session.scalars(
            select(ConsentEvent)
            .where(
                ConsentEvent.tenant_id == tenant_id,
                ConsentEvent.contact_id == contact_id,
            )
            .order_by(ConsentEvent.occurred_at, ConsentEvent.id)
        )
    )
    conversations = list(
        session.scalars(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.contact_id == contact_id,
            )
            .order_by(Conversation.created_at, Conversation.id)
        )
    )
    messages = list(
        session.scalars(
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.conversation_id.in_(conversation_ids),
                message_condition,
            )
            .order_by(Message.occurred_at, Message.id)
        )
    )
    keyword_hits = session.execute(
        select(KeywordHit, KeywordRuleVersion.phrase)
        .join(
            KeywordRuleVersion,
            (
                KeywordRuleVersion.tenant_id == KeywordHit.tenant_id
            )
            & (KeywordRuleVersion.rule_id == KeywordHit.rule_id)
            & (KeywordRuleVersion.rule_version == KeywordHit.rule_version),
        )
        .where(
            KeywordHit.tenant_id == tenant_id,
            KeywordHit.message_id.in_(message_ids),
        )
        .order_by(KeywordHit.matched_at, KeywordHit.id)
    ).all()

    counts = {
        "identities": len(identities),
        "consents": len(consents),
        "conversations": len(conversations),
        "messages": len(messages),
        "keyword_hits": len(keyword_hits),
    }
    report = {
        "schema_version": _SCHEMA_VERSION,
        "generated_at": iso(now()),
        "tenant_code": tenant.code,
        "subject": {
            "id": contact.id,
            "phone_e164": contact.phone_e164,
            "display_name": contact.display_name,
            "tags": list(contact.tags),
            "source": contact.source,
            "suppressed": contact.suppressed,
            "erased_at": iso(contact.erased_at) if contact.erased_at else None,
            "version": contact.version,
            "created_at": iso(contact.created_at),
            "updated_at": iso(contact.updated_at),
        },
        "identities": [
            {
                "id": row.id,
                "identity_type": row.identity_type,
                "external_id": row.external_id,
                "first_seen_at": iso(row.first_seen_at),
                "last_seen_at": iso(row.last_seen_at),
            }
            for row in identities
        ],
        "consents": [
            {
                "id": row.id,
                "channel": row.channel,
                "purpose": row.purpose,
                "action": row.action,
                "source": row.source,
                "evidence_ref": row.evidence_ref,
                "policy_version": row.policy_version,
                "occurred_at": iso(row.occurred_at),
            }
            for row in consents
        ],
        "conversations": [
            {
                "id": row.id,
                "connection_id": row.connection_id,
                "external_chat_id": row.external_chat_id,
                "last_message_at": (
                    iso(row.last_message_at) if row.last_message_at else None
                ),
                "last_inbound_at": (
                    iso(row.last_inbound_at) if row.last_inbound_at else None
                ),
                "archived": row.archived,
                "starred": row.starred,
                "version": row.version,
                "created_at": iso(row.created_at),
                "updated_at": iso(row.updated_at),
            }
            for row in conversations
        ],
        "messages": [
            {
                "id": row.id,
                "conversation_id": row.conversation_id,
                "connection_id": row.connection_id,
                "seq": row.seq,
                "direction": row.direction,
                "kind": row.kind,
                "body": row.body,
                "file_id": row.file_id,
                "external_message_id": row.external_message_id,
                "status": row.status,
                "occurred_at": iso(row.occurred_at),
                "error_code": row.error_code,
            }
            for row in messages
        ],
        "keyword_hits": [
            {
                "id": hit.id,
                "rule_id": hit.rule_id,
                "rule_version": hit.rule_version,
                "phrase": phrase,
                "message_id": hit.message_id,
                "conversation_id": hit.conversation_id,
                "matched_at": iso(hit.matched_at),
            }
            for hit, phrase in keyword_hits
        ],
        "scope": {
            "included": [
                "contact_profile",
                "contact_identities",
                "consent_events",
                "conversations",
                "text_messages",
                "keyword_hits",
            ],
            "excluded": [
                "attachment_bytes",
                "member_assignments",
                "member_read_cursors",
                "audit_logs",
                "billing_records",
                "backup_data",
            ],
        },
        "counts": counts,
    }
    content = json.dumps(
        report,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(content) > _MAX_EXPORT_BYTES:
        raise _too_large("隐私导出报告超过 10 MiB")
    return content, counts
