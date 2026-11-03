"""受控人工 unknown 消息补账；不调用 provider、不重发消息。"""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.modules.conversations.message_reconciliation import (
    MESSAGE_METRIC,
    resolve_message_reservation,
)
from app.modules.conversations.models import (
    Message,
    MessageReconciliationRecord,
    QuotaReservation,
)
from app.modules.conversations.receipts import apply_receipt_status
from app.modules.conversations.service import message_view
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity import audit
from app.modules.identity.services.common import ServiceError, iso

_OPERATION = "message.reconcile"
_IDEMPOTENCY_TTL = timedelta(hours=24)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _request_hash(
    message_id: str,
    expected_version: int,
    target_status: str,
    evidence_kind: str,
    evidence_ref: str,
    observed_at: datetime,
) -> str:
    payload = {
        "message_id": message_id,
        "version": expected_version,
        "target_status": target_status,
        "evidence_kind": evidence_kind,
        "evidence_ref": evidence_ref,
        "observed_at": observed_at.astimezone(UTC).isoformat(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _result(
    message: Message,
    record: MessageReconciliationRecord,
) -> dict[str, Any]:
    return {
        "message": message_view(
            message,
            reconciliation_required=False,
        ),
        "reconciliation": {
            "id": record.id,
            "target_status": record.target_status,
            "evidence_kind": record.evidence_kind,
            "evidence_ref": record.evidence_ref,
            "observed_at": iso(record.observed_at),
            "version": record.version,
        },
    }


def _idempotency_record(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    idempotency_key: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    query = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == _OPERATION,
        IdempotencyRecord.key == idempotency_key,
    )
    return session.execute(
        query.with_for_update() if current else query
    ).scalar_one_or_none()


def _replay(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    message_id: str,
    idempotency_key: str,
    request_hash: str,
    current: bool = False,
) -> dict[str, Any] | None:
    existing = _idempotency_record(
        session,
        tenant_id=tenant_id,
        member_id=member_id,
        idempotency_key=idempotency_key,
        current=current,
    )
    if existing is None:
        return None
    if existing.expires_at <= _now():
        session.delete(existing)
        session.flush()
        return None
    if existing.request_hash != request_hash:
        raise ServiceError(
            STATE_CONFLICT,
            "Idempotency-Key 已用于不同补账请求",
            status_code=409,
        )
    record_query = select(MessageReconciliationRecord).where(
        MessageReconciliationRecord.tenant_id == tenant_id,
        MessageReconciliationRecord.id == existing.resource_id,
    )
    message_query = select(Message).where(
        Message.tenant_id == tenant_id,
        Message.id == message_id,
    )
    if current:
        record_query = record_query.with_for_update()
        message_query = message_query.with_for_update()
    record = session.execute(record_query).scalar_one_or_none()
    message = session.execute(message_query).scalar_one_or_none()
    if record is None or message is None:
        raise ServiceError(STATE_CONFLICT, "补账幂等结果已失效", status_code=409)
    return _result(message, record)


def reconcile_unknown_message(
    tenant_id: str,
    member_id: str,
    message_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
    target_status: str,
    evidence_kind: str,
    evidence_ref: str,
    observed_at: datetime,
    trace_id: str | None = None,
) -> dict[str, Any]:
    """用人工证据结算 unknown 消息；所有写入共享一个事务且只执行一次。"""

    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ServiceError(
            VALIDATION_FAILED,
            "observed_at 必须包含时区",
            status_code=422,
        )
    evidence_ref = evidence_ref.strip()
    if target_status not in {"accepted", "delivered", "read", "failed"}:
        raise ServiceError(VALIDATION_FAILED, "target_status 非法", status_code=422)
    if evidence_kind not in {"provider_export", "support_ticket"}:
        raise ServiceError(VALIDATION_FAILED, "evidence_kind 非法", status_code=422)
    if "://" in evidence_ref:
        raise ServiceError(
            VALIDATION_FAILED,
            "evidence_ref 必须是不透明引用，不能是 URL",
            status_code=422,
        )
    if not re.fullmatch(r"[A-Za-z0-9._:/=-]{1,255}", evidence_ref):
        raise ServiceError(VALIDATION_FAILED, "evidence_ref 非法", status_code=422)
    normalized_observed_at = observed_at.astimezone(UTC).replace(tzinfo=None)
    digest = _request_hash(
        message_id,
        expected_version,
        target_status,
        evidence_kind,
        evidence_ref,
        observed_at,
    )
    with db.session() as session:
        replay = _replay(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            message_id=message_id,
            idempotency_key=idempotency_key,
            request_hash=digest,
        )
        if replay is not None:
            return replay

        message = session.execute(
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.id == message_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if message is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "消息不存在", status_code=404)

        replay = _replay(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            message_id=message_id,
            idempotency_key=idempotency_key,
            request_hash=digest,
            current=True,
        )
        if replay is not None:
            return replay
        if message.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "消息版本已变化", status_code=409)
        if (
            message.direction != "outbound"
            or message.kind != "text"
            or message.status != "unknown"
        ):
            raise ServiceError(
                STATE_CONFLICT,
                "消息当前不可人工补账",
                status_code=409,
            )
        observed_floor = message.occurred_at - timedelta(minutes=5)
        observed_ceiling = _now() + timedelta(minutes=5)
        if not observed_floor <= normalized_observed_at <= observed_ceiling:
            raise ServiceError(
                VALIDATION_FAILED,
                "observed_at 超出消息允许核对窗口",
                status_code=422,
            )

        reservation = session.execute(
            select(QuotaReservation)
            .where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.metric == MESSAGE_METRIC,
                QuotaReservation.operation_id == message.id,
                QuotaReservation.status == "reconciliation_required",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if reservation is None:
            raise ServiceError(
                STATE_CONFLICT,
                "消息没有待对账预留",
                status_code=409,
            )
        existing_record = session.execute(
            select(MessageReconciliationRecord.id).where(
                MessageReconciliationRecord.tenant_id == tenant_id,
                MessageReconciliationRecord.message_id == message.id,
            )
        ).scalar_one_or_none()
        if existing_record is not None:
            raise ServiceError(STATE_CONFLICT, "消息已有补账记录", status_code=409)

        reservation_target: Literal["consumed", "released"] = (
            "released" if target_status == "failed" else "consumed"
        )
        if not resolve_message_reservation(
            session,
            tenant_id=tenant_id,
            message_id=message.id,
            target=reservation_target,
        ):
            raise ServiceError(STATE_CONFLICT, "额度结算失败", status_code=409)
        if not apply_receipt_status(message, target_status):
            raise ServiceError(STATE_CONFLICT, "消息状态不可推进", status_code=409)

        record = MessageReconciliationRecord(
            tenant_id=tenant_id,
            message_id=message.id,
            actor_membership_id=member_id,
            target_status=target_status,
            evidence_kind=evidence_kind,
            evidence_ref=evidence_ref,
            observed_at=normalized_observed_at,
            request_hash=digest,
        )
        session.add(record)
        session.flush()
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action=_OPERATION,
            resource_type="message",
            resource_id=message.id,
            redacted_diff={
                "target_status": target_status,
                "evidence_kind": evidence_kind,
                "evidence_ref": evidence_ref,
                "observed_at": normalized_observed_at.isoformat(),
            },
            trace_id=trace_id,
        )
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation=_OPERATION,
                key=idempotency_key,
                request_hash=digest,
                resource_id=record.id,
                http_status=200,
                expires_at=_now() + _IDEMPOTENCY_TTL,
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            replay = _replay(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                message_id=message_id,
                idempotency_key=idempotency_key,
                request_hash=digest,
                current=True,
            )
            if replay is not None:
                return replay
            raise ServiceError(
                STATE_CONFLICT,
                "补账请求并发冲突",
                status_code=409,
            ) from exc
        return _result(message, record)
