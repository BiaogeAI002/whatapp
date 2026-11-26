"""F06.01 租户会话、消息读取与成员已读水位。"""

import hashlib
import logging
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, func, or_, select, text
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app import db
from app.core.errors import (
    FORBIDDEN,
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.core.request_id import get_request_id
from app.integrations.providers.base import ProviderEvent
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    ConversationAssignment,
    ConversationRead,
    Message,
    MessageAttachment,
    QuotaReservation,
)
from app.modules.files.models import FileRecord
from app.modules.identity.models import Membership
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services.common import ServiceError, iso

_CONVERSATION_NOT_FOUND = "会话不存在"
_MESSAGE_NOT_FOUND = "消息不存在"
logger = logging.getLogger(__name__)
_CURSOR_INVALID = "cursor 无效或已失效"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _mask_phone(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 7:
        return f"{value[:2]}{'*' * max(1, len(value) - 4)}{value[-2:]}"
    return f"{value[:3]}{'*' * (len(value) - 7)}{value[-4:]}"


def _conversation_views(
    session: Session,
    tenant_id: str,
    rows: list[Conversation],
    member_id: str,
) -> list[dict[str, Any]]:
    if not rows:
        return []
    conversation_ids = [row.id for row in rows]
    contact_ids = [row.contact_id for row in rows]
    contacts = {
        row.id: row
        for row in session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id.in_(contact_ids),
            )
        ).scalars()
    }
    assignments = {
        row.conversation_id: row.membership_id
        for row in session.execute(
            select(ConversationAssignment).where(
                ConversationAssignment.tenant_id == tenant_id,
                ConversationAssignment.conversation_id.in_(conversation_ids),
            )
        ).scalars()
    }
    read_seqs = {
        row.conversation_id: row.last_read_seq
        for row in session.execute(
            select(ConversationRead).where(
                ConversationRead.tenant_id == tenant_id,
                ConversationRead.membership_id == member_id,
                ConversationRead.conversation_id.in_(conversation_ids),
            )
        ).scalars()
    }
    unread_conditions = [
        and_(
            Message.conversation_id == conversation_id,
            Message.seq > read_seqs.get(conversation_id, 0),
        )
        for conversation_id in conversation_ids
    ]
    unread_counts = {
        conversation_id: count
        for conversation_id, count in session.execute(
            select(Message.conversation_id, func.count())
            .where(
                Message.tenant_id == tenant_id,
                Message.direction == "inbound",
                or_(*unread_conditions),
            )
            .group_by(Message.conversation_id)
        ).all()
    }
    result: list[dict[str, Any]] = []
    for row in rows:
        contact = contacts.get(row.contact_id)
        result.append(
            {
                "id": row.id,
                "connection_id": row.connection_id,
                "contact_id": row.contact_id,
                "contact_display_name": contact.display_name if contact else None,
                "phone_masked": _mask_phone(contact.phone_e164 if contact else None),
                "external_chat_id": row.external_chat_id,
                "last_message_at": iso(row.last_message_at) if row.last_message_at else None,
                "last_inbound_at": iso(row.last_inbound_at) if row.last_inbound_at else None,
                "unread_count": unread_counts.get(row.id, 0),
                "archived": row.archived,
                "starred": row.starred,
                "assigned_membership_id": assignments.get(row.id),
                "version": row.version,
            }
        )
    return result


def _api_conversation_views(
    session: Session,
    tenant_id: str,
    rows: list[Conversation],
) -> list[dict[str, Any]]:
    """K 视图只返回会话内容元数据，不暴露成员未读和负责人状态。"""

    if not rows:
        return []
    contacts = {
        row.id: row
        for row in session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id.in_([row.contact_id for row in rows]),
            )
        ).scalars()
    }
    return [
        {
            "id": row.id,
            "connection_id": row.connection_id,
            "contact_id": row.contact_id,
            "contact_display_name": (
                contacts[row.contact_id].display_name
                if row.contact_id in contacts
                else None
            ),
            "phone_masked": _mask_phone(
                contacts[row.contact_id].phone_e164
                if row.contact_id in contacts
                else None
            ),
            "last_message_at": iso(row.last_message_at) if row.last_message_at else None,
            "last_inbound_at": iso(row.last_inbound_at) if row.last_inbound_at else None,
            "archived": row.archived,
            "starred": row.starred,
            "version": row.version,
        }
        for row in rows
    ]


def list_conversations(
    tenant_id: str,
    member_id: str | None,
    *,
    allowed_connection_ids: tuple[str, ...] | None = None,
    connection_id: str | None,
    q: str | None,
    archived: bool | None,
    starred: bool | None,
    unread: bool | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions: list[ColumnElement[bool]] = []
    cursor_conditions: list[ColumnElement[bool]] = []
    if unread is not None and member_id is None:
        raise ServiceError(
            FORBIDDEN,
            "K 不提供成员未读筛选",
            status_code=403,
        )
    if allowed_connection_ids is not None:
        connection_scope = Conversation.connection_id.in_(allowed_connection_ids)
        conditions.append(connection_scope)
        cursor_conditions.append(connection_scope)
    if connection_id:
        conditions.append(Conversation.connection_id == connection_id)
    if archived is not None:
        conditions.append(Conversation.archived == archived)
    if starred is not None:
        conditions.append(Conversation.starred == starred)
    if q:
        contact_search = [Contact.display_name.like(f"%{q}%")]
        # K 仅按联系人显示名搜索；外部 JID 含号码，不能作为会话枚举 oracle。
        if member_id is not None:
            contact_search.append(Contact.phone_e164.like(f"%{q}%"))
        contact_match = Conversation.contact_id.in_(
            select(Contact.id).where(
                Contact.tenant_id == tenant_id,
                or_(*contact_search),
            )
        )
        search_conditions = [contact_match]
        if member_id is not None:
            search_conditions.append(Conversation.external_chat_id.like(f"%{q}%"))
        conditions.append(
            or_(*search_conditions)
        )
    with db.session() as session:
        if member_id is not None:
            read_seq = (
                select(ConversationRead.last_read_seq)
                .where(
                    ConversationRead.tenant_id == tenant_id,
                    ConversationRead.membership_id == member_id,
                    ConversationRead.conversation_id == Conversation.id,
                )
                .correlate(Conversation)
                .scalar_subquery()
            )
            effective_read_seq = func.coalesce(read_seq, 0)
            # 没有游标等价于 0；只有成员游标之后的 inbound 消息才进入未读集合。
            unread_exists = exists(
                select(Message.id).where(
                    Message.tenant_id == tenant_id,
                    Message.conversation_id == Conversation.id,
                    Message.direction == "inbound",
                    Message.seq > effective_read_seq,
                )
            )
            if unread is True:
                conditions.append(unread_exists)
            elif unread is False:
                conditions.append(~unread_exists)
        rows, next_cursor = created_at_cursor_page(
            session,
            Conversation,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions,
            cursor_conditions=cursor_conditions,
        )
        if member_id is None:
            return _api_conversation_views(session, tenant_id, rows), next_cursor
        return _conversation_views(session, tenant_id, rows, member_id), next_cursor


def _conversation_row(
    session: Session,
    tenant_id: str,
    conversation_id: str,
    allowed_connection_ids: tuple[str, ...] | None = None,
):
    conditions = [
        Conversation.tenant_id == tenant_id,
        Conversation.id == conversation_id,
    ]
    if allowed_connection_ids is not None:
        conditions.append(Conversation.connection_id.in_(allowed_connection_ids))
    return session.execute(select(Conversation).where(*conditions)).scalar_one_or_none()


def get_conversation(
    tenant_id: str,
    member_id: str | None,
    conversation_id: str,
    *,
    allowed_connection_ids: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    with db.session() as session:
        row = _conversation_row(
            session,
            tenant_id,
            conversation_id,
            allowed_connection_ids,
        )
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONVERSATION_NOT_FOUND, status_code=404)
        if member_id is None:
            return _api_conversation_views(session, tenant_id, [row])[0]
        return _conversation_views(session, tenant_id, [row], member_id)[0]


def ensure_conversation(
    tenant_id: str,
    member_id: str,
    *,
    connection_id: str,
    contact_id: str,
) -> tuple[dict[str, Any], bool]:
    """收敛同租户、同连接、同联系人的唯一本地会话。"""

    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection.id).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "连接不存在", status_code=404)
        contact = session.execute(
            select(Contact.id).where(
                Contact.tenant_id == tenant_id,
                Contact.id == contact_id,
            )
        ).scalar_one_or_none()
        if contact is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "联系人不存在", status_code=404)
        existing = session.execute(
            select(Conversation).where(
                Conversation.tenant_id == tenant_id,
                Conversation.connection_id == connection_id,
                Conversation.contact_id == contact_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _conversation_views(session, tenant_id, [existing], member_id)[0], False
        row = Conversation(
            tenant_id=tenant_id,
            connection_id=connection_id,
            contact_id=contact_id,
            external_chat_id=None,
            last_message_seq=0,
            archived=False,
            starred=False,
        )
        session.add(row)
        try:
            session.commit()
        except IntegrityError as exc:
            # 并发请求可能同时看不到既有行，唯一键裁决后回读胜出的同一会话。
            session.rollback()
            existing = session.execute(
                select(Conversation).where(
                    Conversation.tenant_id == tenant_id,
                    Conversation.connection_id == connection_id,
                    Conversation.contact_id == contact_id,
                )
            ).scalar_one_or_none()
            if existing is None:
                raise ServiceError(STATE_CONFLICT, "会话状态冲突", status_code=409) from exc
            return _conversation_views(session, tenant_id, [existing], member_id)[0], False
        return _conversation_views(session, tenant_id, [row], member_id)[0], True


def patch_conversation(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONVERSATION_NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本冲突", status_code=409)
        if "archived" in changes:
            row.archived = changes["archived"]
        if "starred" in changes:
            row.starred = changes["starred"]
        row.version += 1
        session.commit()
        return _conversation_views(session, tenant_id, [row], member_id)[0]


def assign_conversation(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    target_membership_id: str,
    expected_version: int,
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONVERSATION_NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本冲突", status_code=409)
        target = session.execute(
            select(Membership.id).where(
                Membership.tenant_id == tenant_id,
                Membership.id == target_membership_id,
                Membership.status == "active",
            )
        ).scalar_one_or_none()
        if target is None:
            # 负责人必须仍是本租户 active 成员，停用/跨租户成员不暴露存在性差异。
            raise ServiceError(RESOURCE_NOT_FOUND, "成员不存在", status_code=404)
        assignment = session.execute(
            select(ConversationAssignment)
            .where(
                ConversationAssignment.tenant_id == tenant_id,
                ConversationAssignment.conversation_id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        now = _now()
        if assignment is None:
            assignment = ConversationAssignment(
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                membership_id=target_membership_id,
                assigned_at=now,
            )
            session.add(assignment)
        else:
            assignment.membership_id = target_membership_id
            assignment.assigned_at = now
            assignment.version += 1
        row.version += 1
        session.commit()
        return _conversation_views(session, tenant_id, [row], member_id)[0]


def mark_read(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    last_message_id: str,
) -> None:
    with db.session() as session:
        conversation = _conversation_row(session, tenant_id, conversation_id)
        if conversation is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONVERSATION_NOT_FOUND, status_code=404)
        sequence = session.execute(
            select(Message.seq).where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == conversation_id,
                Message.id == last_message_id,
            )
        ).scalar_one_or_none()
        if sequence is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _MESSAGE_NOT_FOUND, status_code=404)
        now = _now()
        statement = mysql_insert(ConversationRead).values(
            tenant_id=tenant_id,
            id=str(uuid4()),
            conversation_id=conversation_id,
            membership_id=member_id,
            last_read_seq=sequence,
            created_at=now,
            updated_at=now,
            version=1,
        )
        # upsert 用 GREATEST 保留较大序号，旧页面或重复请求不能让本人游标回退。
        statement = statement.on_duplicate_key_update(
            last_read_seq=func.greatest(
                ConversationRead.last_read_seq, statement.inserted.last_read_seq
            ),
            updated_at=statement.inserted.updated_at,
            version=ConversationRead.version + 1,
        )
        session.execute(statement)
        session.commit()



def _attachment_view(
    attachment: MessageAttachment | None,
    file_row: FileRecord | None,
) -> dict[str, Any] | None:
    if attachment is None:
        return None
    downloadable = bool(
        attachment.status == "ready"
        and file_row is not None
        and file_row.status == "ready"
    )
    return {
        "status": attachment.status,
        "media_type": attachment.media_type,
        "filename": file_row.filename if file_row else None,
        "mime": (
            file_row.detected_mime or file_row.declared_mime
            if file_row
            else None
        ),
        "size_bytes": file_row.size_bytes if file_row else None,
        "downloadable": downloadable,
        "error_code": attachment.error_code,
    }


def _attachment_views(
    session: Session,
    tenant_id: str,
    messages: list[Message],
) -> dict[str, dict[str, Any]]:
    if not messages:
        return {}
    message_ids = [message.id for message in messages]
    attachments = {
        row.message_id: row
        for row in session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == tenant_id,
                MessageAttachment.message_id.in_(message_ids),
            )
        ).scalars()
    }
    file_ids = [
        row.file_id
        for row in attachments.values()
        if row.file_id is not None
    ]
    files = {
        row.id: row
        for row in session.execute(
            select(FileRecord).where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id.in_(file_ids),
            )
        ).scalars()
    }
    return {
        message_id: view
        for message_id, attachment in attachments.items()
        if (
            view := _attachment_view(
                attachment,
                files.get(attachment.file_id) if attachment.file_id else None,
            )
        )
        is not None
    }


def message_view(
    row: Message,
    *,
    reconciliation_required: bool = False,
    attachment: dict[str, Any] | None = None,

) -> dict[str, Any]:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "connection_id": row.connection_id,
        "direction": row.direction,
        "kind": row.kind,
        "body": row.body,
        "caption": row.caption,
        "file_id": row.file_id,
        "external_message_id": row.external_message_id,
        "message_template_id": row.message_template_id,
        "template_version": row.template_version,
        "locale": row.locale,
        "occurred_at": iso(row.occurred_at),
        "status": row.status,
        "error_code": row.error_code,
        "version": row.version,
        "reconciliation_required": reconciliation_required,
        "attachment": attachment,
    }


def api_message_view(row: Message) -> dict[str, Any]:
    """K 可读正文与投递状态；供应商 ID、文件引用和媒体说明保留在 M 面。"""

    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "connection_id": row.connection_id,
        "direction": row.direction,
        "kind": row.kind,
        "body": row.body,
        "occurred_at": iso(row.occurred_at),
        "status": row.status,
        "version": row.version,
    }


def _reconciliation_required_ids(
    session: Session,
    tenant_id: str,
    message_ids: list[str],
) -> set[str]:
    if not message_ids:
        return set()
    return set(
        session.execute(
            select(QuotaReservation.operation_id).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.metric == "messages",
                QuotaReservation.operation_id.in_(message_ids),
                QuotaReservation.status == "reconciliation_required",
            )
        ).scalars()
    )


def list_messages(
    tenant_id: str,
    conversation_id: str,
    *,
    allowed_connection_ids: tuple[str, ...] | None = None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        if _conversation_row(
            session,
            tenant_id,
            conversation_id,
            allowed_connection_ids,
        ) is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONVERSATION_NOT_FOUND, status_code=404)
        statement = select(Message).where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
        )
        if cursor is not None:
            try:
                anchor_id = str(UUID(cursor))
            except ValueError as exc:
                raise ServiceError(INVALID_REQUEST, _CURSOR_INVALID, status_code=400) from exc
            anchor = session.execute(
                select(Message.seq).where(
                    Message.tenant_id == tenant_id,
                    Message.conversation_id == conversation_id,
                    Message.id == anchor_id,
                )
            ).scalar_one_or_none()
            if anchor is None:
                # 锚点必须属于当前会话；跨会话、跨租户和已删除锚点统一视为失效游标。
                raise ServiceError(INVALID_REQUEST, _CURSOR_INVALID, status_code=400)
            statement = statement.where(Message.seq > anchor)
        rows = list(
            session.execute(statement.order_by(Message.seq, Message.id).limit(limit + 1))
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = page[-1].id if len(rows) > limit else None
        if allowed_connection_ids is not None:
            return [api_message_view(row) for row in page], next_cursor
        reconciliation_required = _reconciliation_required_ids(
            session,
            tenant_id,
            [row.id for row in page],
        )
        attachments = _attachment_views(session, tenant_id, page)
        return [
            message_view(
                row,
                reconciliation_required=row.id in reconciliation_required,
                attachment=attachments.get(row.id),
            )
            for row in page
        ], next_cursor


def get_message(
    tenant_id: str,
    message_id: str,
    *,
    allowed_connection_ids: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    with db.session() as session:
        conditions = [
            Message.tenant_id == tenant_id,
            Message.id == message_id,
        ]
        if allowed_connection_ids is not None:
            conditions.append(Message.connection_id.in_(allowed_connection_ids))
        row = session.execute(
            select(Message).where(*conditions)
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _MESSAGE_NOT_FOUND, status_code=404)
        if allowed_connection_ids is not None:
            return api_message_view(row)
        reconciliation_required = _reconciliation_required_ids(
            session,
            tenant_id,
            [row.id],
        )
        attachment = _attachment_views(session, tenant_id, [row]).get(row.id)
        return message_view(
            row,
            reconciliation_required=row.id in reconciliation_required,
            attachment=attachment,
        )


def _normalize_remote_jid(remote_jid: str) -> tuple[str, str] | None:
    if remote_jid.endswith("@lid"):
        external_id = remote_jid.removesuffix("@lid")
        return ("lid", external_id) if external_id else None
    if remote_jid.endswith("@s.whatsapp.net"):
        number = remote_jid.removesuffix("@s.whatsapp.net").split(":", 1)[0]
        return ("msisdn", number) if number.isdigit() else None
    # 群聊、广播列表和未知 JID 不进入 F06.01 私聊入站。
    return None


def _provider_time(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, dict):
        low = value.get("low")
        high = value.get("high")
        if isinstance(low, int) and isinstance(high, int):
            value = (high << 32) | (low & 0xFFFFFFFF)
    if isinstance(value, str):
        try:
            value = float(value) if value.replace(".", "", 1).isdigit() else value
        except ValueError:
            value = None
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 100_000_000_000:
            timestamp /= 1000
        try:
            return datetime.fromtimestamp(timestamp, UTC).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return fallback
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=None)
        except ValueError:
            return fallback
    return fallback


def _inbound_content(
    data: dict[str, Any],
) -> tuple[str, str | None, str | None, str | None] | None:
    message = data.get("message")
    if not isinstance(message, dict):
        return None
    text = message.get("conversation")
    if isinstance(text, str) and text.strip():
        return ("text", text, None, None)
    extended = message.get("extendedTextMessage")
    if isinstance(extended, dict):
        text = extended.get("text")
        if isinstance(text, str) and text.strip():
            return ("text", text, None, None)
    for key, media_type in (
        ("imageMessage", "image"),
        ("documentMessage", "document"),
    ):
        media = message.get(key)
        if not isinstance(media, dict):
            continue
        caption = media.get("caption")
        if not isinstance(caption, str) or not caption.strip():
            caption = None
        elif len(caption) > 1024:
            caption = caption[:1024]
        return ("media", None, caption, media_type)
    return None


@contextmanager
def _identity_write_lock(session: Session, lock_name: str):
    # provider 身份是租户级唯一，不同连接并发更新同一身份时需要短临界区收敛。
    acquired = session.execute(text("SELECT GET_LOCK(:name, 5)"), {"name": lock_name}).scalar_one()
    if acquired != 1:
        raise ServiceError(STATE_CONFLICT, "联系人身份忙，请稍后重试", status_code=409)
    try:
        yield
    finally:
        session.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": lock_name}).scalar_one()


def _resolve_contact_for_identity(
    session: Session,
    tenant_id: str,
    *,
    identity_type: str,
    external_id: str,
    display_name: str | None,
    occurred_at: datetime,
) -> Contact:
    identity = session.execute(
        select(ContactIdentity)
        .where(
            ContactIdentity.tenant_id == tenant_id,
            ContactIdentity.identity_type == identity_type,
            ContactIdentity.external_id == external_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    phone = f"+{external_id}" if identity_type == "msisdn" and len(external_id) <= 15 else None
    if identity is not None:
        if occurred_at > identity.last_seen_at:
            identity.last_seen_at = occurred_at
            identity.version += 1
        contact = session.execute(
            select(Contact)
            .where(
                Contact.tenant_id == tenant_id,
                Contact.id == identity.contact_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if contact is None:
            raise ServiceError(STATE_CONFLICT, "联系人身份状态冲突", status_code=409)
        if contact.display_name is None and display_name:
            contact.display_name = display_name
        return contact

    contact = None
    if phone is not None:
        contact = session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.phone_e164 == phone,
            )
        ).scalar_one_or_none()
    if contact is None:
        contact = Contact(
            tenant_id=tenant_id,
            phone_e164=phone,
            display_name=display_name,
            source="evolution_inbound",
            suppressed=False,
        )
        session.add(contact)
        session.flush()
    if contact.display_name is None and display_name:
        contact.display_name = display_name

    session.add(
        ContactIdentity(
            tenant_id=tenant_id,
            contact_id=contact.id,
            identity_type=identity_type,
            external_id=external_id,
            first_seen_at=occurred_at,
            last_seen_at=occurred_at,
        )
    )
    session.flush()
    return contact


def _contact_for_identity(
    session: Session,
    tenant_id: str,
    *,
    identity_type: str,
    external_id: str,
    display_name: str | None,
    occurred_at: datetime,
) -> Contact:
    digest = hashlib.sha256(f"{tenant_id}:{identity_type}:{external_id}".encode()).hexdigest()
    with _identity_write_lock(session, f"wa-identity:{digest[:52]}"):
        return _resolve_contact_for_identity(
            session,
            tenant_id,
            identity_type=identity_type,
            external_id=external_id,
            display_name=display_name,
            occurred_at=occurred_at,
        )


def ingest_inbound_message(
    session: Session,
    tenant_id: str,
    connection: BusinessConnection,
    event: ProviderEvent,
) -> dict[str, Any] | None:
    """把一条 Evolution 私聊文本或媒体事件归一化为会话事实。"""

    if event.event.lower().replace("_", ".") != "messages.upsert":
        return None
    data = event.payload.get("data")
    if not isinstance(data, dict):
        return None
    key = data.get("key")
    if not isinstance(key, dict) or key.get("fromMe") not in (False, 0):
        return None
    remote_jid = key.get("remoteJid")
    message_id = key.get("id")
    if not isinstance(remote_jid, str) or not isinstance(message_id, str):
        return None
    if not message_id or len(message_id) > 255:
        return None
    identity = _normalize_remote_jid(remote_jid)
    content = _inbound_content(data)
    if identity is None or content is None:
        return None
    kind, body, caption, media_type = content
    if body is not None and len(body) > 4096:
        return None
    identity_type, external_id = identity
    if len(external_id) > 255:
        return None

    existing = session.execute(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.connection_id == connection.id,
            Message.external_message_id == message_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return message_view(existing)

    occurred_at = _provider_time(data.get("messageTimestamp"), event.provider_event_at)
    display_name = data.get("pushName")
    if not isinstance(display_name, str) or not display_name.strip():
        display_name = None
    elif len(display_name) > 80:
        display_name = display_name[:80]
    contact = _contact_for_identity(
        session,
        tenant_id,
        identity_type=identity_type,
        external_id=external_id,
        display_name=display_name,
        occurred_at=occurred_at,
    )

    conversation = session.execute(
        select(Conversation)
        .where(
            Conversation.tenant_id == tenant_id,
            Conversation.connection_id == connection.id,
            Conversation.contact_id == contact.id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if conversation is None:
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=contact.id,
            external_chat_id=remote_jid,
            last_message_seq=0,
            archived=False,
            starred=False,
        )
        session.add(conversation)
        session.flush()
    elif conversation.external_chat_id is None:
        conversation.external_chat_id = remote_jid

    # connection 行锁之外的调用者仍可能并发；会话锁后再次按外部 ID 收敛重复消息。
    existing = session.execute(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.connection_id == connection.id,
            Message.external_message_id == message_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return message_view(existing)

    conversation.last_message_seq += 1
    if conversation.last_message_at is None or occurred_at > conversation.last_message_at:
        conversation.last_message_at = occurred_at
    if conversation.last_inbound_at is None or occurred_at > conversation.last_inbound_at:
        conversation.last_inbound_at = occurred_at
    message = Message(
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        connection_id=connection.id,
        seq=conversation.last_message_seq,
        direction="inbound",
        kind=kind,
        body=body,
        caption=caption,
        external_message_id=message_id,
        occurred_at=occurred_at,
    )
    session.add(message)
    session.flush()
    if kind == "media":
        assert media_type is not None
        attachment = MessageAttachment(
            tenant_id=tenant_id,
            message_id=message.id,
            media_type=media_type,
            status="pending_fetch",
            file_id=None,
            fetch_attempt=0,
            scan_attempt=0,
            next_retry_at=None,
            lease_until=None,
            lease_generation=0,
            error_code=None,
        )
        session.add(attachment)
        session.flush()
        logger.info(
            "media_attachment",
            extra={
                "event": "media_attachment",
                "request_id": get_request_id(),
                "tenant_id": tenant_id,
                "message_id": message.id,
                "attachment_id": attachment.id,
                "media_state": attachment.status,
                "error_code": attachment.error_code,
            },
        )
    else:
        # 入站正文落库后立即在同一事务生成关键词事实，failed webhook 重放不会留下半条规则命中。
        from app.modules.keywords.service import record_message_keyword_hits

        record_message_keyword_hits(session, message)
    return message_view(message)


ingest_inbound_text = ingest_inbound_message
