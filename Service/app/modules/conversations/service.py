"""F06.01 租户会话、消息读取与成员已读水位。"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import (
    Contact,
    Conversation,
    ConversationAssignment,
    ConversationRead,
    Message,
)
from app.modules.identity.models import Membership
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services.common import ServiceError, iso

_CONVERSATION_NOT_FOUND = "会话不存在"
_MESSAGE_NOT_FOUND = "消息不存在"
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


def list_conversations(
    tenant_id: str,
    member_id: str,
    *,
    connection_id: str | None,
    q: str | None,
    archived: bool | None,
    starred: bool | None,
    unread: bool | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions: list[ColumnElement[bool]] = []
    if connection_id:
        conditions.append(Conversation.connection_id == connection_id)
    if archived is not None:
        conditions.append(Conversation.archived == archived)
    if starred is not None:
        conditions.append(Conversation.starred == starred)
    if q:
        conditions.append(
            Conversation.contact_id.in_(
                select(Contact.id).where(
                    Contact.tenant_id == tenant_id,
                    or_(
                        Contact.display_name.like(f"%{q}%"),
                        Contact.phone_e164.like(f"%{q}%"),
                    ),
                )
            )
            | Conversation.external_chat_id.like(f"%{q}%")
        )
    with db.session() as session:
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
        )
        return _conversation_views(session, tenant_id, rows, member_id), next_cursor


def _conversation_row(session: Session, tenant_id: str, conversation_id: str):
    return session.execute(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == conversation_id,
        )
    ).scalar_one_or_none()


def get_conversation(tenant_id: str, member_id: str, conversation_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = _conversation_row(session, tenant_id, conversation_id)
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONVERSATION_NOT_FOUND, status_code=404)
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


def _message_view(row: Message) -> dict[str, Any]:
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
        "occurred_at": iso(row.occurred_at),
        "status": row.status,
        "version": row.version,
    }


def list_messages(
    tenant_id: str,
    conversation_id: str,
    *,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        if _conversation_row(session, tenant_id, conversation_id) is None:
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
        return [_message_view(row) for row in page], next_cursor


def get_message(tenant_id: str, message_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.id == message_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _MESSAGE_NOT_FOUND, status_code=404)
        return _message_view(row)
