"""Build a bounded, tenant-scoped manifest for an approved Contact erase."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.modules.connections.models import ConnectionEventInbox
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)
from app.modules.exports.models import ExportJob
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError
from app.modules.keywords.models import KeywordHit
from app.modules.privacy.models import PrivacyRequest

_MAX_ERASE_FILES = 200
_ACTIVE_OUTBOUND_STATUSES = {"queued", "submitting", "retry_wait", "unknown"}
_ACTIVE_IMPORT_STATUSES = {"validating", "processing"}
_ACTIVE_PRIVACY_EXPORT_STATUSES = {"pending", "running", "retrying"}


@dataclass(frozen=True)
class EraseFileCandidate:
    file_id: str
    reason: str


@dataclass(frozen=True)
class ErasePlan:
    tenant_id: str
    contact_id: str
    conversation_ids: tuple[str, ...]
    message_ids: tuple[str, ...]
    external_message_ids: tuple[str, ...]
    import_ids: tuple[str, ...]
    files: tuple[EraseFileCandidate, ...]
    inbox_event_ids: tuple[str, ...]
    counts: dict[str, int]


def _conflict(
    code: str,
    message: str,
    *,
    status_code: int = 409,
) -> ServiceError:
    return ServiceError(code, message, status_code=status_code)


def _enforce_file_limit(
    candidates: Sequence[EraseFileCandidate],
) -> None:
    if len(candidates) > _MAX_ERASE_FILES:
        raise _conflict(
            "PRIVACY_ERASE_FILE_LIMIT",
            "隐私擦除关联文件超过 200 个",
        )


def _reject_active_external_work(
    session: Session,
    *,
    tenant_id: str,
    contact_id: str,
    messages: Sequence[Message],
) -> None:
    # F06.02B 已纳入入站图片和文档；其字节仍由 messages.file_id 精确映射到
    # 隐私 File 清理，模板等未获批消息类型继续在任何不可逆写入前阻断擦除。
    unsupported_kinds = sorted(
        {message.kind for message in messages if message.kind not in {"text", "media"}}
    )
    if unsupported_kinds:
        raise _conflict(
            "PRIVACY_ERASE_ACTIVITY_CONFLICT",
            "隐私擦除暂不支持当前消息类型",
        )
    if any(
        message.direction == "outbound"
        and message.status in _ACTIVE_OUTBOUND_STATUSES
        for message in messages
    ):
        raise _conflict(
            "PRIVACY_ERASE_DELIVERY_PENDING",
            "隐私擦除前仍有未确定结果的外发消息",
        )

    running_export = session.execute(
        select(JobRun.id)
        .join(
            PrivacyRequest,
            and_(
                PrivacyRequest.tenant_id == JobRun.tenant_id,
                PrivacyRequest.job_id == JobRun.id,
            ),
        )
        .where(
            PrivacyRequest.tenant_id == tenant_id,
            PrivacyRequest.subject_type == "contact",
            PrivacyRequest.subject_id == contact_id,
            PrivacyRequest.action == "export",
            PrivacyRequest.decision == "approved",
            JobRun.status.in_(_ACTIVE_PRIVACY_EXPORT_STATUSES),
        )
        .limit(1)
    ).first()
    if running_export is not None:
        raise _conflict(
            "PRIVACY_ERASE_ACTIVITY_CONFLICT",
            "隐私导出仍在执行",
        )


def _collect_erase_files(
    session: Session,
    *,
    tenant_id: str,
    contact_id: str,
    import_ids: Sequence[str],
    messages: Sequence[Message],
) -> tuple[EraseFileCandidate, ...]:
    candidates: dict[str, str] = {}

    def add_rows(rows: Sequence[Any], reason: str) -> None:
        for row in rows:
            file_id = row.file_id if hasattr(row, "file_id") else row[0]
            if file_id is not None:
                candidates.setdefault(str(file_id), reason)

    add_rows(
        session.execute(
            select(ExportJob.file_id).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.dataset == "contacts",
                ExportJob.file_id.is_not(None),
            )
        ).all(),
        "contact_export",
    )
    add_rows(
        session.execute(
            select(ExportJob.file_id).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.dataset == "privacy_contact",
                ExportJob.file_id.is_not(None),
                func.json_unquote(
                    func.json_extract(ExportJob.filters, "$.subject_id")
                )
                == contact_id,
            )
        ).all(),
        "privacy_export",
    )

    if import_ids:
        add_rows(
            session.execute(
                select(ContactImport.file_id).where(
                    ContactImport.tenant_id == tenant_id,
                    ContactImport.id.in_(import_ids),
                    ContactImport.file_id.is_not(None),
                )
            ).all(),
            "import_source",
        )
        import_id_text = [str(value) for value in import_ids]
        add_rows(
            session.execute(
                select(ExportJob.file_id).where(
                    ExportJob.tenant_id == tenant_id,
                    ExportJob.dataset == "import_errors",
                    ExportJob.file_id.is_not(None),
                    func.json_unquote(
                        func.json_extract(ExportJob.filters, "$.import_id")
                    ).in_(import_id_text),
                )
            ).all(),
            "import_errors_export",
        )

    message_file_ids = {
        row.file_id for row in messages if row.file_id is not None
    }
    if message_file_ids:
        add_rows(
            [(file_id,) for file_id in message_file_ids],
            "message_attachment",
        )

    result = tuple(
        EraseFileCandidate(file_id=file_id, reason=reason)
        for file_id, reason in sorted(candidates.items())
    )
    _enforce_file_limit(result)
    return result


def _matching_inbox_event_ids(
    session: Session,
    *,
    tenant_id: str,
    remote_jids: Sequence[str],
    external_message_ids: Sequence[str],
) -> tuple[str, ...]:
    conditions = []
    if remote_jids:
        conditions.append(
            func.json_unquote(
                func.json_extract(
                    ConnectionEventInbox.payload,
                    "$.data.key.remoteJid",
                )
            ).in_(remote_jids)
        )
    if external_message_ids:
        conditions.append(
            func.json_unquote(
                func.json_extract(
                    ConnectionEventInbox.payload,
                    "$.data.key.id",
                )
            ).in_(external_message_ids)
        )
    if not conditions:
        return ()
    return tuple(
        sorted(
            session.scalars(
                select(ConnectionEventInbox.id).where(
                    ConnectionEventInbox.tenant_id == tenant_id,
                    or_(*conditions),
                )
            )
        )
    )


def preflight_contact_erase(
    session: Session,
    tenant_id: str,
    contact_id: str,
) -> ErasePlan:
    """Return the exact erase scope or raise before any irreversible write."""

    contact = session.get(Contact, (tenant_id, contact_id))
    if contact is None or contact.erased_at is not None:
        raise _conflict(
            "PRIVACY_ERASE_SUBJECT_UNAVAILABLE",
            "隐私擦除主体不存在或已经擦除",
            status_code=404,
        )

    conversations = tuple(
        session.scalars(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.contact_id == contact_id,
            )
            .order_by(Conversation.created_at, Conversation.id)
        )
    )
    conversation_ids = tuple(row.id for row in conversations)
    messages = tuple(
        session.scalars(
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.conversation_id.in_(conversation_ids),
            )
            .order_by(Message.occurred_at, Message.id)
        )
    )
    _reject_active_external_work(
        session,
        tenant_id=tenant_id,
        contact_id=contact_id,
        messages=messages,
    )

    import_rows = tuple(
        session.scalars(
            select(ContactImportRow.id).where(
                ContactImportRow.tenant_id == tenant_id,
                ContactImportRow.contact_id == contact_id,
            )
        )
    )
    import_ids = tuple(
        sorted(
            set(
                session.scalars(
                    select(ContactImportRow.import_id).where(
                        ContactImportRow.tenant_id == tenant_id,
                        ContactImportRow.contact_id == contact_id,
                    )
                )
            )
        )
    )
    if import_ids:
        active_import = session.execute(
            select(ContactImport.id)
            .where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id.in_(import_ids),
                ContactImport.status.in_(_ACTIVE_IMPORT_STATUSES),
            )
            .limit(1)
        ).first()
        if active_import is not None:
            raise _conflict(
                "PRIVACY_ERASE_ACTIVITY_CONFLICT",
                "主体仍有关联的进行中 Import",
            )

    files = _collect_erase_files(
        session,
        tenant_id=tenant_id,
        contact_id=contact_id,
        import_ids=import_ids,
        messages=messages,
    )
    message_ids = tuple(row.id for row in messages)
    external_message_ids = tuple(
        sorted(
            {
                row.external_message_id
                for row in messages
                if row.external_message_id is not None
            }
        )
    )
    remote_jids = tuple(
        sorted(
            {
                row.external_chat_id
                for row in conversations
                if row.external_chat_id is not None
            }
        )
    )
    inbox_event_ids = _matching_inbox_event_ids(
        session,
        tenant_id=tenant_id,
        remote_jids=remote_jids,
        external_message_ids=external_message_ids,
    )
    identity_count = int(
        session.execute(
            select(func.count(ContactIdentity.id)).where(
                ContactIdentity.tenant_id == tenant_id,
                ContactIdentity.contact_id == contact_id,
            )
        ).scalar_one()
    )
    consent_count = int(
        session.execute(
            select(func.count(ConsentEvent.id)).where(
                ConsentEvent.tenant_id == tenant_id,
                ConsentEvent.contact_id == contact_id,
            )
        ).scalar_one()
    )
    keyword_hit_count = (
        int(
            session.execute(
                select(func.count(KeywordHit.id)).where(
                    KeywordHit.tenant_id == tenant_id,
                    KeywordHit.message_id.in_(message_ids),
                )
            ).scalar_one()
        )
        if message_ids
        else 0
    )
    return ErasePlan(
        tenant_id=tenant_id,
        contact_id=contact_id,
        conversation_ids=conversation_ids,
        message_ids=message_ids,
        external_message_ids=external_message_ids,
        import_ids=import_ids,
        files=files,
        inbox_event_ids=inbox_event_ids,
        counts={
            "consents": consent_count,
            "conversations": len(conversation_ids),
            "files": len(files),
            "identities": identity_count,
            "import_rows": len(import_rows),
            "keyword_hits": keyword_hit_count,
            "messages": len(message_ids),
        },
    )
