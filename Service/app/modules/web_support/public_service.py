"""F07.01-B 公开访客咨询最小闭环（Bearer V，开关默认关闭）。"""

import hashlib
import secrets
import threading
import time
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import (
    AUTH_REQUIRED,
    IDEMPOTENCY_CONFLICT,
    RATE_LIMITED,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
)
from app.modules.identity.models import Membership
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.web_support.models import (
    VisitorConversation,
    VisitorMessage,
    VisitorReadCursor,
    VisitorSession,
    VisitorTab,
)

_NOT_FOUND = "资源不存在"
_UNAUTHORIZED = "访客凭据无效"
_CONFLICT_TEXT = "client_message_id 已用于不同正文"
_WINDOW_SECONDS = 60

_lock = threading.Lock()
_hits: dict[str, tuple[float, int]] = {}


def _settings() -> Settings:
    return Settings()


def require_enabled(settings: Settings | None = None) -> Settings:
    resolved = settings or _settings()
    if (
        not resolved.web_support_public_enabled
        or not resolved.web_support_public_tenant_id
        or not resolved.web_support_public_site_slug
    ):
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    return resolved


def _hit(key: str, limit: int) -> None:
    """进程内固定窗口限流；仅防突发，不是安全边界。"""

    current = time.monotonic()
    with _lock:
        started, count = _hits.get(key, (current, 0))
        if current - started >= _WINDOW_SECONDS:
            started, count = current, 0
        count += 1
        _hits[key] = (started, count)
        retry_after = max(1, int(_WINDOW_SECONDS - (current - started)) + 1)
    if count > limit:
        raise ServiceError(
            RATE_LIMITED,
            "请求过于频繁",
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )


def reset_rate_limits() -> None:
    with _lock:
        _hits.clear()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def _session_view(row: VisitorSession, token: str) -> dict[str, Any]:
    return {
        "session_id": row.id,
        "token": token,
        "token_type": "Bearer",
        "expires_at": iso(row.expires_at),
        "privacy_version": row.privacy_version,
    }


def _conversation_view(row: VisitorConversation) -> dict[str, Any]:
    return {
        "id": row.id,
        "status": row.status,
        "last_message_seq": row.last_message_seq,
        "last_message_at": iso(row.last_message_at) if row.last_message_at else None,
        "created_at": iso(row.created_at),
    }


def _message_view(row: VisitorMessage) -> dict[str, Any]:
    return {
        "seq": row.seq,
        "sender_type": row.sender_type,
        "text": row.body,
        "occurred_at": iso(row.occurred_at),
    }


def issue_session(
    *,
    site_slug: str,
    tab_id: str,
    privacy_version: str,
    peer_ip: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    resolved = require_enabled(settings)
    if site_slug != resolved.web_support_public_site_slug:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    _hit(f"issue-ip:{peer_ip}", resolved.web_support_public_issue_per_minute_per_ip)
    _hit(f"issue-site:{site_slug}", resolved.web_support_public_issue_per_minute_per_site)
    tenant_id = resolved.web_support_public_tenant_id
    assert tenant_id is not None
    occurred = now()
    expires_at = occurred + timedelta(
        seconds=resolved.web_support_public_token_ttl_seconds
    )
    token = _new_token()
    session_id = str(uuid.uuid4())
    with db.session() as session:
        session.add(
            VisitorSession(
                tenant_id=tenant_id,
                id=session_id,
                publication_id=None,
                privacy_version=privacy_version,
                expires_at=expires_at,
                created_at=occurred,
                updated_at=occurred,
            )
        )
        session.add(
            VisitorTab(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                visitor_session_id=session_id,
                tab_id=tab_id,
                token_hash=_token_hash(token),
                expires_at=expires_at,
                created_at=occurred,
                updated_at=occurred,
            )
        )
        session.commit()
        row = session.get(VisitorSession, (tenant_id, session_id))
        assert row is not None
        return _session_view(row, token)


def authenticate(
    request,
    settings: Settings | None = None,
) -> tuple[VisitorSession, VisitorTab, Settings]:
    resolved = require_enabled(settings)
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        raise ServiceError(AUTH_REQUIRED, _UNAUTHORIZED, status_code=401)
    token = header[7:].strip()
    if not token:
        raise ServiceError(AUTH_REQUIRED, _UNAUTHORIZED, status_code=401)
    tenant_id = resolved.web_support_public_tenant_id
    assert tenant_id is not None
    with db.session() as session:
        tab = session.execute(
            select(VisitorTab).where(
                VisitorTab.tenant_id == tenant_id,
                VisitorTab.token_hash == _token_hash(token),
            )
        ).scalar_one_or_none()
        if tab is None or tab.revoked_at is not None or tab.expires_at <= now():
            raise ServiceError(AUTH_REQUIRED, _UNAUTHORIZED, status_code=401)
        row = session.get(VisitorSession, (tenant_id, tab.visitor_session_id))
        if row is None or row.expires_at <= now():
            raise ServiceError(AUTH_REQUIRED, _UNAUTHORIZED, status_code=401)
        session.expunge(tab)
        session.expunge(row)
        return row, tab, resolved


def resume(
    request,
    settings: Settings | None = None,
) -> dict[str, Any]:
    row, tab, resolved = authenticate(request, settings)
    _hit(f"resume:{row.id}", resolved.web_support_public_resume_per_minute)
    token = _new_token()
    with db.session() as session:
        stored = session.get(VisitorTab, (row.tenant_id, tab.id), with_for_update=True)
        assert stored is not None
        stored.token_hash = _token_hash(token)
        stored.updated_at = now()
        session.commit()
    return _session_view(row, token)


def _conversation_for_session(
    session: Session,
    tenant_id: str,
    conversation_id: str,
    visitor_session_id: str,
    *,
    lock: bool = False,
) -> VisitorConversation:
    # 非法 id（非 UUID）与「不存在」同形 404：不落到绑定层抛 500，也不泄漏格式差异。
    try:
        conversation_key = str(uuid.UUID(str(conversation_id)))
    except (ValueError, AttributeError, TypeError):
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404) from None
    stmt = select(VisitorConversation).where(
        VisitorConversation.tenant_id == tenant_id,
        VisitorConversation.id == conversation_key,
        VisitorConversation.visitor_session_id == visitor_session_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    return row


def _existing_message(
    session: Session,
    tenant_id: str,
    visitor_session_id: str,
    client_message_id: str,
) -> VisitorMessage | None:
    return session.execute(
        select(VisitorMessage).where(
            VisitorMessage.tenant_id == tenant_id,
            VisitorMessage.sender_type == "visitor",
            VisitorMessage.sender_id == visitor_session_id,
            VisitorMessage.client_message_id == client_message_id,
        )
    ).scalar_one_or_none()


def _apply_visitor_transition(
    session: Session,
    conversation: VisitorConversation,
) -> None:
    if conversation.status == "waiting":
        member = (
            session.get(Membership, (conversation.tenant_id, conversation.assignee_id))
            if conversation.assignee_id is not None
            else None
        )
        active = member is not None and member.status == "active"
        conversation.status = "assigned" if active else "open"
        if not active:
            conversation.assignee_id = None
    elif conversation.status == "resolved":
        conversation.status = "open"
        conversation.assignee_id = None


def _append_visitor_message(
    session: Session,
    conversation: VisitorConversation,
    visitor_session_id: str,
    client_message_id: str,
    text: str,
) -> VisitorMessage:
    occurred = now()
    row = VisitorMessage(
        tenant_id=conversation.tenant_id,
        conversation_id=conversation.id,
        sender_type="visitor",
        sender_id=visitor_session_id,
        client_message_id=client_message_id,
        seq=conversation.last_message_seq + 1,
        body=text,
        occurred_at=occurred,
        created_at=occurred,
        updated_at=occurred,
    )
    session.add(row)
    _apply_visitor_transition(session, conversation)
    conversation.last_message_seq = row.seq
    conversation.last_message_at = occurred
    conversation.version += 1
    conversation.updated_at = occurred
    return row


def create_inquiry(
    request,
    *,
    client_message_id: str,
    text: str,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], bool]:
    row, _, resolved = authenticate(request, settings)
    _hit(f"message:{row.id}", resolved.web_support_public_message_per_minute)
    tenant_id = row.tenant_id
    for attempt in range(2):
        try:
            with db.session() as session:
                lock_row = session.get(
                    VisitorSession,
                    (tenant_id, row.id),
                    with_for_update=True,
                )
                assert lock_row is not None
                existing = _existing_message(
                    session, tenant_id, row.id, client_message_id
                )
                if existing is not None:
                    if existing.body != text:
                        raise ServiceError(
                            IDEMPOTENCY_CONFLICT, _CONFLICT_TEXT, status_code=409
                        )
                    conversation = session.get(
                        VisitorConversation,
                        (tenant_id, existing.conversation_id),
                    )
                    assert conversation is not None
                    return {
                        "conversation": _conversation_view(conversation),
                        "message": _message_view(existing),
                    }, False
                latest = session.execute(
                    select(VisitorConversation)
                    .where(
                        VisitorConversation.tenant_id == tenant_id,
                        VisitorConversation.visitor_session_id == row.id,
                    )
                    .order_by(
                        VisitorConversation.created_at.desc(),
                        VisitorConversation.id.desc(),
                    )
                    .limit(1)
                ).scalar_one_or_none()
                if latest is None or latest.status == "closed":
                    created = True
                    occurred = now()
                    conversation = VisitorConversation(
                        tenant_id=tenant_id,
                        id=str(uuid.uuid4()),
                        visitor_session_id=row.id,
                        publication_id=None,
                        previous_conversation_id=(
                            latest.id if latest is not None else None
                        ),
                        assignee_id=None,
                        status="open",
                        last_message_seq=0,
                        last_message_at=None,
                        created_at=occurred,
                        updated_at=occurred,
                    )
                    session.add(conversation)
                    session.flush()
                else:
                    created = False
                    conversation = session.execute(
                        select(VisitorConversation)
                        .where(
                            VisitorConversation.tenant_id == tenant_id,
                            VisitorConversation.id == latest.id,
                        )
                        .with_for_update()
                    ).scalar_one()
                message = _append_visitor_message(
                    session, conversation, row.id, client_message_id, text
                )
                session.commit()
                return {
                    "conversation": _conversation_view(conversation),
                    "message": _message_view(message),
                }, created
        except IntegrityError:
            if attempt == 1:
                raise
    raise RuntimeError("unreachable")


def list_messages(
    request,
    conversation_id: str,
    *,
    after_seq: int,
    limit: int,
    settings: Settings | None = None,
) -> dict[str, Any]:
    row, _, _ = authenticate(request, settings)
    with db.session() as session:
        conversation = _conversation_for_session(
            session, row.tenant_id, conversation_id, row.id
        )
        rows = list(
            session.execute(
                select(VisitorMessage)
                .where(
                    VisitorMessage.tenant_id == row.tenant_id,
                    VisitorMessage.conversation_id == conversation.id,
                    VisitorMessage.seq > after_seq,
                )
                .order_by(VisitorMessage.seq, VisitorMessage.id)
                .limit(limit + 1)
            ).scalars()
        )
        more = len(rows) > limit
        visible = rows[:limit]
        return {
            "conversation": _conversation_view(conversation),
            "messages": [_message_view(item) for item in visible],
            "next_after_seq": visible[-1].seq if more and visible else None,
        }


def post_message(
    request,
    conversation_id: str,
    *,
    client_message_id: str,
    text: str,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], bool]:
    row, _, resolved = authenticate(request, settings)
    _hit(f"message:{row.id}", resolved.web_support_public_message_per_minute)
    tenant_id = row.tenant_id
    for attempt in range(2):
        try:
            with db.session() as session:
                conversation = _conversation_for_session(
                    session, tenant_id, conversation_id, row.id, lock=True
                )
                existing = _existing_message(
                    session, tenant_id, row.id, client_message_id
                )
                if existing is not None:
                    if existing.body != text:
                        raise ServiceError(
                            IDEMPOTENCY_CONFLICT, _CONFLICT_TEXT, status_code=409
                        )
                    return _message_view(existing), False
                if conversation.status == "closed":
                    raise ServiceError(
                        STATE_CONFLICT,
                        "已关闭会话不能继续回复",
                        status_code=409,
                    )
                message = _append_visitor_message(
                    session, conversation, row.id, client_message_id, text
                )
                session.commit()
                return _message_view(message), True
        except IntegrityError:
            if attempt == 1:
                raise
    raise RuntimeError("unreachable")


def mark_read(
    request,
    conversation_id: str,
    *,
    through_seq: int,
    settings: Settings | None = None,
) -> dict[str, Any]:
    row, _, resolved = authenticate(request, settings)
    _hit(f"read:{row.id}", resolved.web_support_public_read_per_minute)
    with db.session() as session:
        conversation = _conversation_for_session(
            session, row.tenant_id, conversation_id, row.id, lock=True
        )
        if through_seq > conversation.last_message_seq:
            raise ServiceError(
                VALIDATION_FAILED,
                "through_seq 超出会话当前最大 seq",
                status_code=422,
            )
        cursor = session.execute(
            select(VisitorReadCursor)
            .where(
                VisitorReadCursor.tenant_id == row.tenant_id,
                VisitorReadCursor.conversation_id == conversation.id,
                VisitorReadCursor.visitor_session_id == row.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if cursor is None:
            cursor = VisitorReadCursor(
                tenant_id=row.tenant_id,
                id=str(uuid.uuid4()),
                conversation_id=conversation.id,
                visitor_session_id=row.id,
                read_seq=through_seq,
            )
            session.add(cursor)
        else:
            cursor.read_seq = max(cursor.read_seq, through_seq)
            cursor.version += 1
        session.commit()
        return {"read_seq": cursor.read_seq}
