"""F07.01-A web-support domain service."""

import base64
import binascii
import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.identity.models import Membership
from app.modules.identity.services.common import ServiceError, now
from app.modules.web_support.models import (
    VisitorConversation,
    VisitorConversationView,
    VisitorMessage,
)

_NOT_FOUND = "网站客服会话不存在"
_VERSION = "版本冲突"
_INVALID_CURSOR = "cursor 无效或已失效"
_CURSOR_VERSION = 1


def _conversation_view(
    session: Session,
    row: VisitorConversation,
    member_id: str,
) -> dict[str, Any]:
    state = session.execute(
        select(VisitorConversationView).where(
            VisitorConversationView.tenant_id == row.tenant_id,
            VisitorConversationView.membership_id == member_id,
            VisitorConversationView.conversation_id == row.id,
        )
    ).scalar_one_or_none()
    read_seq = state.read_seq if state is not None else 0
    hidden_before_seq = state.hidden_before_seq if state is not None else 0
    unread = session.execute(
        select(func.count(VisitorMessage.id)).where(
            VisitorMessage.tenant_id == row.tenant_id,
            VisitorMessage.conversation_id == row.id,
            VisitorMessage.sender_type == "visitor",
            VisitorMessage.seq > read_seq,
        )
    ).scalar_one()
    return {
        "id": row.id,
        "visitor_session_id": row.visitor_session_id,
        "visitor_label": f"访客 {row.visitor_session_id.removeprefix('-')[:8]}",
        "publication_id": row.publication_id,
        "previous_conversation_id": row.previous_conversation_id,
        "assignee_id": row.assignee_id,
        "status": row.status,
        "last_message_seq": row.last_message_seq,
        "last_message_at": row.last_message_at,
        "unread_count": int(unread),
        "my_read_seq": read_seq,
        "hidden_before_seq": hidden_before_seq,
        "version": row.version,
    }


def _message_view(row: VisitorMessage) -> dict[str, Any]:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "sender_type": row.sender_type,
        "sender_id": row.sender_id,
        "client_message_id": row.client_message_id,
        "seq": row.seq,
        "text": row.body,
        "occurred_at": row.occurred_at,
        "version": row.version,
    }


def _cursor_fingerprint(
    tenant_id: str,
    *,
    status: str | None,
    assignee_id: str | None,
) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "status": status,
            "assignee_id": assignee_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _encode_cursor(anchor_id: str, fingerprint: str) -> str:
    payload = json.dumps(
        {"v": _CURSOR_VERSION, "anchor": anchor_id, "filters": fingerprint},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if payload.get("v") != _CURSOR_VERSION:
            raise ValueError
        return str(uuid.UUID(payload["anchor"])), str(payload["filters"])
    except (
        KeyError,
        TypeError,
        ValueError,
        binascii.Error,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400) from exc


def list_conversations(
    tenant_id: str,
    member_id: str,
    *,
    status: str | None,
    assignee_id: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    fingerprint = _cursor_fingerprint(
        tenant_id,
        status=status,
        assignee_id=assignee_id,
    )
    conditions = [VisitorConversation.tenant_id == tenant_id]
    if status is not None:
        conditions.append(VisitorConversation.status == status)
    if assignee_id is not None:
        conditions.append(VisitorConversation.assignee_id == assignee_id)
    with db.session() as session:
        statement = select(VisitorConversation).where(*conditions)
        if cursor is not None:
            anchor_id, filters = _decode_cursor(cursor)
            if filters != fingerprint:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            anchor = session.execute(
                select(VisitorConversation.created_at).where(
                    VisitorConversation.tenant_id == tenant_id,
                    VisitorConversation.id == anchor_id,
                    *conditions,
                )
            ).scalar_one_or_none()
            if anchor is None:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            statement = statement.where(
                or_(
                    VisitorConversation.created_at > anchor,
                    and_(
                        VisitorConversation.created_at == anchor,
                        VisitorConversation.id > anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(
                    VisitorConversation.created_at,
                    VisitorConversation.id,
                ).limit(limit + 1)
            )
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(page[-1].id, fingerprint)
            if len(rows) > limit and page
            else None
        )
        return [
            _conversation_view(session, row, member_id)
            for row in page
        ], next_cursor


def get_conversation(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        row = _row(session, tenant_id, conversation_id)
        return _conversation_view(session, row, member_id)


def claim_conversation(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    expected_version: int,
) -> dict[str, Any]:
    with db.session() as session:
        row = _row(session, tenant_id, conversation_id, lock=True)
        _expect_version(row, expected_version)
        if row.status != "open":
            raise ServiceError(STATE_CONFLICT, "会话已被接手或不再可接手", status_code=409)
        row.assignee_id = member_id
        row.status = "assigned"
        row.version += 1
        row.updated_at = now()
        session.commit()
        return _conversation_view(session, row, member_id)


def transfer_conversation(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    target_member_id: str,
    expected_version: int,
) -> dict[str, Any]:
    with db.session() as session:
        row = _row(session, tenant_id, conversation_id, lock=True)
        _expect_version(row, expected_version)
        _expect_assignee(row, member_id)
        if row.status not in {"assigned", "waiting"}:
            raise ServiceError(STATE_CONFLICT, "当前会话状态不允许转交", status_code=409)
        target = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant_id,
                Membership.id == target_member_id,
                Membership.status == "active",
            )
        ).scalar_one_or_none()
        if target is None:
            raise ServiceError(INVALID_REQUEST, "转交目标成员无效", status_code=400)
        row.assignee_id = target_member_id
        row.status = "assigned"
        row.version += 1
        row.updated_at = now()
        session.commit()
        return _conversation_view(session, row, member_id)


def transition_conversation(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    action: str,
    expected_version: int,
) -> dict[str, Any]:
    with db.session() as session:
        row = _row(session, tenant_id, conversation_id, lock=True)
        _expect_version(row, expected_version)
        _expect_assignee(row, member_id)
        transitions = {
            "wait": ({"assigned"}, "waiting"),
            "resolve": ({"assigned", "waiting"}, "resolved"),
            "close": ({"open", "assigned", "waiting", "resolved"}, "closed"),
        }
        allowed, target = transitions[action]
        if row.status not in allowed:
            raise ServiceError(STATE_CONFLICT, "当前会话状态不允许该操作", status_code=409)
        row.status = target
        row.version += 1
        row.updated_at = now()
        session.commit()
        return _conversation_view(session, row, member_id)


def list_messages(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    after_seq: int,
    limit: int,
) -> list[dict[str, Any]]:
    with db.session() as session:
        _row(session, tenant_id, conversation_id)
        state = _view_state(session, tenant_id, member_id, conversation_id)
        rows = session.execute(
            select(VisitorMessage)
            .where(
                VisitorMessage.tenant_id == tenant_id,
                VisitorMessage.conversation_id == conversation_id,
                VisitorMessage.seq > max(after_seq, state.hidden_before_seq),
            )
            .order_by(VisitorMessage.seq, VisitorMessage.id)
            .limit(limit)
        ).scalars()
        return [_message_view(row) for row in rows]


def create_member_message(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    client_message_id: str,
    text: str,
) -> tuple[dict[str, Any], bool]:
    for attempt in range(2):
        try:
            with db.session() as session:
                conversation = _row(session, tenant_id, conversation_id, lock=True)
                _expect_assignee(conversation, member_id)
                if conversation.status == "closed":
                    raise ServiceError(STATE_CONFLICT, "已关闭会话不能继续回复", status_code=409)
                existing = session.execute(
                    select(VisitorMessage).where(
                        VisitorMessage.tenant_id == tenant_id,
                        VisitorMessage.conversation_id == conversation_id,
                        VisitorMessage.sender_type == "member",
                        VisitorMessage.sender_id == member_id,
                        VisitorMessage.client_message_id == client_message_id,
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    if existing.body != text:
                        raise ServiceError(
                            STATE_CONFLICT,
                            "client_message_id 已用于不同正文",
                            status_code=409,
                        )
                    return _message_view(existing), False
                occurred_at = now()
                row = VisitorMessage(
                    tenant_id=tenant_id,
                    conversation_id=conversation_id,
                    sender_type="member",
                    sender_id=member_id,
                    client_message_id=client_message_id,
                    seq=conversation.last_message_seq + 1,
                    body=text,
                    occurred_at=occurred_at,
                    created_at=occurred_at,
                    updated_at=occurred_at,
                    version=1,
                )
                session.add(row)
                conversation.last_message_seq = row.seq
                conversation.last_message_at = occurred_at
                conversation.version += 1
                conversation.updated_at = occurred_at
                session.commit()
                return _message_view(row), True
        except IntegrityError:
            if attempt == 1:
                raise
    raise RuntimeError("unreachable")


def mark_read(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    message_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        conversation = _row(session, tenant_id, conversation_id, lock=True)
        message = _message(session, tenant_id, conversation_id, message_id)
        state = _view_state(
            session,
            tenant_id,
            member_id,
            conversation_id,
            create=True,
            lock=True,
        )
        state.read_seq = max(state.read_seq, message.seq)
        state.version += 1
        state.updated_at = now()
        session.commit()
        return _conversation_view(session, conversation, member_id)


def hide_before(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    message_id: str,
) -> None:
    with db.session() as session:
        _row(session, tenant_id, conversation_id)
        message = _message(session, tenant_id, conversation_id, message_id)
        state = _view_state(
            session,
            tenant_id,
            member_id,
            conversation_id,
            create=True,
            lock=True,
        )
        state.hidden_before_seq = max(state.hidden_before_seq, message.seq)
        state.version += 1
        state.updated_at = now()
        session.commit()


def _row(
    session: Session,
    tenant_id: str,
    conversation_id: str,
    *,
    lock: bool = False,
) -> VisitorConversation:
    statement = select(VisitorConversation).where(
        VisitorConversation.tenant_id == tenant_id,
        VisitorConversation.id == conversation_id,
    )
    if lock:
        statement = statement.with_for_update()
    row = session.execute(statement).scalar_one_or_none()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    return row


def _message(
    session: Session,
    tenant_id: str,
    conversation_id: str,
    message_id: str,
) -> VisitorMessage:
    row = session.execute(
        select(VisitorMessage).where(
            VisitorMessage.tenant_id == tenant_id,
            VisitorMessage.conversation_id == conversation_id,
            VisitorMessage.id == message_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ServiceError(INVALID_REQUEST, "消息不属于当前会话", status_code=400)
    return row


def _view_state(
    session: Session,
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    create: bool = False,
    lock: bool = False,
) -> VisitorConversationView:
    statement = select(VisitorConversationView).where(
        VisitorConversationView.tenant_id == tenant_id,
        VisitorConversationView.membership_id == member_id,
        VisitorConversationView.conversation_id == conversation_id,
    )
    if lock:
        statement = statement.with_for_update()
    state = session.execute(statement).scalar_one_or_none()
    if state is None and create:
        timestamp = now()
        state = VisitorConversationView(
            tenant_id=tenant_id,
            membership_id=member_id,
            conversation_id=conversation_id,
            read_seq=0,
            hidden_before_seq=0,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(state)
        session.flush()
    if state is None:
        return VisitorConversationView(
            tenant_id=tenant_id,
            membership_id=member_id,
            conversation_id=conversation_id,
            read_seq=0,
            hidden_before_seq=0,
            version=1,
        )
    return state


def _expect_version(row: VisitorConversation, expected_version: int) -> None:
    if row.version != expected_version:
        raise ServiceError(VERSION_CONFLICT, _VERSION, status_code=409)


def _expect_assignee(row: VisitorConversation, member_id: str) -> None:
    if row.assignee_id != member_id:
        raise ServiceError(STATE_CONFLICT, "当前成员不是会话负责人", status_code=409)
