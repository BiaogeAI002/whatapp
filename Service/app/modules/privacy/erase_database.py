"""Delete Contact domain content and persist a PII-free tombstone."""

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.modules.connections.models import ConnectionEventInbox
from app.modules.contact_imports.models import ContactImportRow
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    ConversationAssignment,
    ConversationRead,
    DeliveryAttempt,
    Message,
    MessageAttachment,
    MessagePolicyCheck,
    MessageReceipt,
    MessageReconciliationRecord,
)
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import now
from app.modules.keywords.models import KeywordHit
from app.modules.privacy.erase_data import ErasePlan
from app.modules.privacy.models import PrivacyRequest
from app.modules.translations.models import TranslationJob

_REDACTED_REASON = "[redacted after privacy erase]"
_INBOX_PAYLOAD = {"redacted": "privacy_erase-v1"}


def _result_count(result) -> int:
    return max(int(result.rowcount or 0), 0)


def erase_contact_database(
    session: Session,
    plan: ErasePlan,
) -> dict[str, int]:
    """Erase the plan inside the caller's transaction and return exact counts."""

    tenant_id = plan.tenant_id
    contact = session.get(Contact, (tenant_id, plan.contact_id))
    if contact is None:
        raise ValueError("erase plan Contact does not exist")

    conversation_ids = plan.conversation_ids
    message_ids = plan.message_ids
    external_ids = plan.external_message_ids

    counts: dict[str, int] = {}
    counts["keyword_hits"] = _result_count(
        session.execute(
            delete(KeywordHit).where(
                KeywordHit.tenant_id == tenant_id,
                KeywordHit.message_id.in_(message_ids),
            )
        )
    )
    counts["messages"] = 0
    counts["message_reconciliation_records"] = 0
    counts["translations"] = 0
    if message_ids:
        session.execute(
            delete(MessagePolicyCheck).where(
                MessagePolicyCheck.tenant_id == tenant_id,
                MessagePolicyCheck.message_id.in_(message_ids),
            )
        )
        session.execute(
            delete(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == tenant_id,
                DeliveryAttempt.message_id.in_(message_ids),
            )
        )
        receipt_conditions = [MessageReceipt.message_id.in_(message_ids)]
        if external_ids:
            receipt_conditions.append(
                MessageReceipt.external_message_id.in_(external_ids)
            )
        session.execute(
            delete(MessageReceipt).where(
                MessageReceipt.tenant_id == tenant_id,
                or_(*receipt_conditions),
            )
        )
        # F06.02B 的附件生命周期行必须先于消息删除；消息复合外键没有级联，
        # 保留该行既会泄露附件状态，也会让已经删除私有字节的擦除无法完成。
        session.execute(
            delete(MessageAttachment).where(
                MessageAttachment.tenant_id == tenant_id,
                MessageAttachment.message_id.in_(message_ids),
            )
        )
        # F21.02 的补账记录同样没有级联。隐私擦除是“只追加”证据的明确例外：
        # 先删除与目标消息绑定的补账记录，保留不含正文/联系方式的租户审计。
        counts["message_reconciliation_records"] = _result_count(
            session.execute(
                delete(MessageReconciliationRecord).where(
                    MessageReconciliationRecord.tenant_id == tenant_id,
                    MessageReconciliationRecord.message_id.in_(message_ids),
                )
            )
        )
        # F07.03 翻译行引用 messages(tenant_id,id) 且无级联；必须先删，
        # 否则带翻译的消息擦除会撞 ER 1451（F21.03-B2 阻塞级）。
        translation_ids = list(
            session.execute(
                select(TranslationJob.id).where(
                    TranslationJob.tenant_id == tenant_id,
                    TranslationJob.message_id.in_(message_ids),
                )
            ).scalars()
        )
        counts["translations"] = _result_count(
            session.execute(
                delete(TranslationJob).where(
                    TranslationJob.tenant_id == tenant_id,
                    TranslationJob.message_id.in_(message_ids),
                )
            )
        )
        # 只删翻译行会把 pending/running 的 JobRun 留成孤儿，worker 永远卡在队首；
        # 同一擦除事务把它们置 failed/RESOURCE_ERASED（succeeded/failed 历史不动）。
        counts["translation_job_runs"] = 0
        if translation_ids:
            counts["translation_job_runs"] = _result_count(
                session.execute(
                    update(JobRun)
                    .where(
                        JobRun.tenant_id == tenant_id,
                        JobRun.kind == "translation",
                        JobRun.resource_id.in_(translation_ids),
                        JobRun.status.in_(("pending", "running")),
                    )
                    .values(
                        status="failed",
                        error_code="RESOURCE_ERASED",
                        processed=1,
                        failed=1,
                        lease_until=None,
                    )
                )
            )
        counts["messages"] = _result_count(
            session.execute(
                delete(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.id.in_(message_ids),
                )
            )
        )

    if conversation_ids:
        session.execute(
            delete(ConversationAssignment).where(
                ConversationAssignment.tenant_id == tenant_id,
                ConversationAssignment.conversation_id.in_(conversation_ids),
            )
        )
        session.execute(
            delete(ConversationRead).where(
                ConversationRead.tenant_id == tenant_id,
                ConversationRead.conversation_id.in_(conversation_ids),
            )
        )
    counts["conversations"] = _result_count(
        session.execute(
            delete(Conversation).where(
                Conversation.tenant_id == tenant_id,
                Conversation.id.in_(conversation_ids),
            )
        )
    )

    counts["identities"] = _result_count(
        session.execute(
            delete(ContactIdentity).where(
                ContactIdentity.tenant_id == tenant_id,
                ContactIdentity.contact_id == plan.contact_id,
            )
        )
    )
    counts["consents"] = _result_count(
        session.execute(
            delete(ConsentEvent).where(
                ConsentEvent.tenant_id == tenant_id,
                ConsentEvent.contact_id == plan.contact_id,
            )
        )
    )

    counts["import_rows"] = 0
    if plan.import_ids:
        counts["import_rows"] = _result_count(
            session.execute(
                update(ContactImportRow)
                .where(
                    ContactImportRow.tenant_id == tenant_id,
                    ContactImportRow.contact_id == plan.contact_id,
                )
                .values(
                    normalized_contact_ref=None,
                    phone_ciphertext=None,
                    display_name=None,
                    variables={},
                    updated_at=now(),
                    version=ContactImportRow.version + 1,
                )
            )
        )

    counts["inbox_events"] = 0
    if plan.inbox_event_ids:
        counts["inbox_events"] = _result_count(
            session.execute(
                update(ConnectionEventInbox)
                .where(
                    ConnectionEventInbox.tenant_id == tenant_id,
                    ConnectionEventInbox.id.in_(plan.inbox_event_ids),
                )
                .values(
                    payload=_INBOX_PAYLOAD,
                    updated_at=now(),
                    version=ConnectionEventInbox.version + 1,
                )
            )
        )

    counts["privacy_requests"] = _result_count(
        session.execute(
            update(PrivacyRequest)
            .where(
                PrivacyRequest.tenant_id == tenant_id,
                PrivacyRequest.subject_type == "contact",
                PrivacyRequest.subject_id == plan.contact_id,
            )
            .values(
                reason=_REDACTED_REASON,
                updated_at=now(),
                version=PrivacyRequest.version + 1,
            )
        )
    )

    current = now()
    contact.phone_e164 = None
    contact.display_name = None
    contact.tags = []
    contact.source = "privacy_erase"
    contact.suppressed = True
    contact.erased_at = current
    contact.updated_at = current
    contact.version += 1
    session.flush()
    return counts
