"""F09 keyword rules and hits domain service."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import INTERNAL, RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.conversations.models import Conversation, Message
from app.modules.developer.idempotency import (
    find_idempotency_record,
    is_idempotency_scope_conflict,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import created_at_cursor_page, permissions
from app.modules.identity.services import job_cancel as job_cancel_svc
from app.modules.identity.services.common import ServiceError, now
from app.modules.keywords.models import (
    KeywordHit,
    KeywordHitSequence,
    KeywordRule,
    KeywordRuleVersion,
    KeywordScanRun,
    KeywordViewBaseline,
)

_RULE_NOT_FOUND = "关键词规则不存在"
_IDEMPOTENCY_CONFLICT = "幂等键已用于不同请求"
_SCAN_NOT_FOUND = "关键词扫描不存在"
_SCAN_MAX_WINDOW = timedelta(hours=24)
_SCAN_LEASE = timedelta(minutes=5)
_SCAN_MESSAGE_BATCH_SIZE = 500


def _rule_view(row: KeywordRule) -> dict[str, Any]:
    return {
        "id": row.id,
        "phrase": row.phrase,
        "mode": row.mode,
        "enabled": row.enabled,
        "rule_version": row.rule_version,
        "version": row.version,
    }


def _request_hash(*, phrase: str, mode: str, enabled: bool) -> str:
    payload = json.dumps(
        {"phrase": phrase, "mode": mode, "enabled": enabled},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _add_version(
    session: Session,
    row: KeywordRule,
    *,
    created_by: str,
) -> None:
    session.add(
        KeywordRuleVersion(
            tenant_id=row.tenant_id,
            rule_id=row.id,
            rule_version=row.rule_version,
            phrase=row.phrase,
            mode=row.mode,
            created_by=created_by,
        )
    )


def _scan_view(scan: KeywordScanRun, job: JobRun) -> dict[str, Any]:
    return {
        "id": scan.id,
        "job_id": scan.job_id,
        "mode": scan.mode,
        "status": job.status,
        "from_at": scan.from_at,
        "to_at": scan.to_at,
        "processed": job.processed,
        "succeeded": job.succeeded,
        "failed": job.failed,
        "error_code": job.error_code,
        "last_success_watermark": scan.last_success_watermark,
        "created_at": scan.created_at,
    }


def _ensure_hit_sequence(
    session: Session,
    tenant_id: str,
    *,
    lock: bool,
) -> KeywordHitSequence:
    created = now()
    session.execute(
        mysql_insert(KeywordHitSequence)
        .values(
            tenant_id=tenant_id,
            id=str(uuid.uuid4()),
            created_at=created,
            updated_at=created,
            version=1,
            latest_committed_seq=0,
        )
        .prefix_with("IGNORE")
    )
    statement = select(KeywordHitSequence).where(
        KeywordHitSequence.tenant_id == tenant_id
    )
    if lock:
        statement = statement.with_for_update()
    return session.execute(statement).scalar_one()


def _matches(phrase: str, mode: str, body: str) -> bool:
    phrase_folded = phrase.casefold()
    body_folded = body.casefold()
    return body_folded == phrase_folded if mode == "exact" else phrase_folded in body_folded


def record_message_keyword_hits(
    session: Session,
    message: Message,
) -> int:
    """Match one text message against current enabled rules in the caller transaction."""

    if message.kind != "text" or not message.body:
        return 0
    rules = list(
        session.execute(
            select(KeywordRule).where(
                KeywordRule.tenant_id == message.tenant_id,
                KeywordRule.enabled.is_(True),
            )
        ).scalars()
    )
    matching = [
        (rule.id, rule.rule_version, rule.phrase, rule.mode)
        for rule in rules
        if _matches(rule.phrase, rule.mode, message.body)
    ]
    return _record_rule_matches(session, message, matching)


def _record_rule_matches(
    session: Session,
    message: Message,
    matching: list[tuple[str, int, str, str]],
) -> int:
    """Insert idempotent matches and allocate their tenant sequence under one row lock."""

    if not matching:
        return 0
    sequence = _ensure_hit_sequence(
        session,
        message.tenant_id,
        lock=True,
    )
    inserted = 0
    for rule_id, rule_version, _, _ in matching:
        exists = session.execute(
            select(KeywordHit.id).where(
                KeywordHit.tenant_id == message.tenant_id,
                KeywordHit.rule_id == rule_id,
                KeywordHit.rule_version == rule_version,
                KeywordHit.message_id == message.id,
            )
        ).scalar_one_or_none()
        if exists is not None:
            continue
        sequence.latest_committed_seq += 1
        session.add(
            KeywordHit(
                tenant_id=message.tenant_id,
                rule_id=rule_id,
                rule_version=rule_version,
                message_id=message.id,
                conversation_id=message.conversation_id,
                hit_seq=sequence.latest_committed_seq,
                matched_at=now(),
            )
        )
        inserted += 1
    session.flush()
    return inserted


def _record_snapshot_hits(
    session: Session,
    message: Message,
    rule_versions: dict[str, Any],
    active_rule_ids: set[str],
) -> int:
    if message.kind != "text" or not message.body:
        return 0
    matching = [
        (
            rule_id,
            int(version["rule_version"]),
            str(version["phrase"]),
            str(version["mode"]),
        )
        for rule_id, version in rule_versions.items()
        if rule_id in active_rule_ids
        and isinstance(version, dict)
        and _matches(
            str(version.get("phrase", "")),
            str(version.get("mode", "")),
            message.body,
        )
    ]
    return _record_rule_matches(session, message, matching)


def _baseline_seq(
    session: Session,
    tenant_id: str,
    membership_id: str,
) -> int:
    value = session.execute(
        select(KeywordViewBaseline.baseline_seq).where(
            KeywordViewBaseline.tenant_id == tenant_id,
            KeywordViewBaseline.membership_id == membership_id,
        )
    ).scalar_one_or_none()
    return int(value or 0)


def capture_keyword_baseline(
    tenant_id: str,
    membership_id: str,
) -> dict[str, int]:
    """Capture the current committed hit sequence as this member's new-hit baseline."""

    with db.session() as session:
        sequence = _ensure_hit_sequence(session, tenant_id, lock=True)
        row = session.execute(
            select(KeywordViewBaseline)
            .where(
                KeywordViewBaseline.tenant_id == tenant_id,
                KeywordViewBaseline.membership_id == membership_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            row = KeywordViewBaseline(
                tenant_id=tenant_id,
                membership_id=membership_id,
                baseline_seq=sequence.latest_committed_seq,
            )
            session.add(row)
        else:
            row.baseline_seq = sequence.latest_committed_seq
            row.version += 1
        session.commit()
        return {
            "baseline_seq": row.baseline_seq,
            "version": row.version,
        }


def keyword_summary(
    tenant_id: str,
    membership_id: str,
) -> dict[str, Any]:
    """Return tenant counters and the caller's independent unread hit baseline."""

    with db.session() as session:
        baseline_seq = _baseline_seq(session, tenant_id, membership_id)
        rule_count = session.execute(
            select(func.count(KeywordRule.id)).where(
                KeywordRule.tenant_id == tenant_id
            )
        ).scalar_one()
        enabled_count = session.execute(
            select(func.count(KeywordRule.id)).where(
                KeywordRule.tenant_id == tenant_id,
                KeywordRule.enabled.is_(True),
            )
        ).scalar_one()
        hit_count = session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == tenant_id
            )
        ).scalar_one()
        new_count = session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == tenant_id,
                KeywordHit.hit_seq > baseline_seq,
            )
        ).scalar_one()
        latest_hit_seq = session.execute(
            select(KeywordHitSequence.latest_committed_seq).where(
                KeywordHitSequence.tenant_id == tenant_id
            )
        ).scalar_one_or_none()
        last_pair = session.execute(
            select(KeywordScanRun, JobRun)
            .join(
                JobRun,
                (JobRun.tenant_id == KeywordScanRun.tenant_id)
                & (JobRun.id == KeywordScanRun.job_id),
            )
            .where(KeywordScanRun.tenant_id == tenant_id)
            .order_by(KeywordScanRun.created_at.desc(), KeywordScanRun.id.desc())
            .limit(1)
        ).first()
        return {
            "rule_count": int(rule_count),
            "enabled_count": int(enabled_count),
            "hit_count": int(hit_count),
            "new_count": int(new_count),
            "baseline_seq": baseline_seq,
            "latest_hit_seq": int(latest_hit_seq or 0),
            "last_scan": _scan_view(*last_pair) if last_pair else None,
        }


def _literal_chat_condition(query: str, tenant_id: str):
    normalized = query.strip()
    if not normalized:
        return None
    compact_uuid = normalized.replace("-", "").lower()
    conditions = [
        Conversation.external_chat_id.contains(normalized, autoescape=True)
    ]
    if compact_uuid and all(character in "0123456789abcdef" for character in compact_uuid):
        conditions.append(
            func.lower(func.hex(Conversation.id)).contains(
                compact_uuid,
                autoescape=True,
            )
        )
    return exists(
        select(1).where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == KeywordHit.conversation_id,
            or_(*conditions),
        )
    )


def list_keyword_hits(
    tenant_id: str,
    membership_id: str,
    *,
    rule_id: str | None,
    conversation_id: str | None,
    only_new: bool,
    chat_id_query: str | None,
    content_query: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
    include_body: bool,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    """List tenant hits with literal filters; reads never advance the member baseline."""

    conditions = []
    if rule_id:
        conditions.append(KeywordHit.rule_id == rule_id)
    if conversation_id:
        conditions.append(KeywordHit.conversation_id == conversation_id)
    if from_at:
        conditions.append(KeywordHit.matched_at >= _naive_utc(from_at))
    if to_at:
        conditions.append(KeywordHit.matched_at <= _naive_utc(to_at))
    if chat_id_query and chat_id_query.strip():
        chat_condition = _literal_chat_condition(chat_id_query, tenant_id)
        if chat_condition is not None:
            conditions.append(chat_condition)
    if content_query and content_query.strip():
        conditions.append(
            exists(
                select(1).where(
                    Message.tenant_id == tenant_id,
                    Message.id == KeywordHit.message_id,
                    Message.body.contains(content_query.strip(), autoescape=True),
                )
            )
        )
    with db.session() as session:
        if only_new:
            conditions.append(
                KeywordHit.hit_seq > _baseline_seq(session, tenant_id, membership_id)
            )
        rows, next_cursor = created_at_cursor_page(
            session,
            KeywordHit,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions,
        )
        previews: dict[str, str] = {}
        if include_body and rows:
            previews = {
                message_id: (body or "")[:160]
                for message_id, body in session.execute(
                    select(Message.id, Message.body).where(
                        Message.tenant_id == tenant_id,
                        Message.id.in_([row.message_id for row in rows]),
                    )
                ).all()
            }
        return [
            {
                "id": row.id,
                "rule_id": row.rule_id,
                "rule_version": row.rule_version,
                "message_id": row.message_id,
                "conversation_id": row.conversation_id,
                "hit_seq": row.hit_seq,
                "matched_at": row.matched_at,
                "body_preview": previews.get(row.message_id) if include_body else None,
            }
            for row in rows
        ], next_cursor


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _rule_version_snapshot(
    session: Session,
    tenant_id: str,
) -> dict[str, dict[str, Any]]:
    rows = session.execute(
        select(KeywordRule)
        .where(
            KeywordRule.tenant_id == tenant_id,
            KeywordRule.enabled.is_(True),
        )
        .order_by(KeywordRule.id)
    ).scalars()
    return {
        row.id: {
            "rule_version": row.rule_version,
            "phrase": row.phrase,
            "mode": row.mode,
        }
        for row in rows
    }


def create_keyword_scan(
    tenant_id: str,
    member_id: str,
    *,
    mode: str,
    from_at: datetime,
    to_at: datetime,
) -> dict[str, Any]:
    """Create a bounded scan Job or reuse the tenant's active equivalent."""

    normalized_from = _naive_utc(from_at)
    normalized_to = _naive_utc(to_at)
    if mode not in {"range", "gap_fill"}:
        raise ServiceError("INVALID_REQUEST", "扫描模式无效", status_code=400)

    with db.session() as session:
        # 同租户扫描创建共用命中序号行锁：并发提交相同范围时只能留下一个在途 Job。
        _ensure_hit_sequence(session, tenant_id, lock=True)
        if mode == "gap_fill":
            server_now = now()
            # 只从已到达的成功水位续接；未来区间扫描不能阻断当前积压补扫。
            latest_watermark = session.execute(
                select(func.max(KeywordScanRun.last_success_watermark)).where(
                    KeywordScanRun.tenant_id == tenant_id,
                    KeywordScanRun.last_success_watermark.is_not(None),
                    KeywordScanRun.last_success_watermark <= server_now,
                )
            ).scalar_one()
            if latest_watermark is not None:
                normalized_from = latest_watermark
            # 积压超过 24 小时时每次只推进一段，后续请求从新水位继续，直至追平当前时间。
            normalized_to = min(server_now, normalized_from + _SCAN_MAX_WINDOW)
        if normalized_to <= normalized_from:
            raise ServiceError("INVALID_REQUEST", "扫描结束时间必须晚于开始时间", status_code=400)
        if normalized_to - normalized_from > _SCAN_MAX_WINDOW:
            raise ServiceError("INVALID_REQUEST", "关键词扫描范围不能超过 24 小时", status_code=400)
        snapshot = _rule_version_snapshot(session, tenant_id)
        active = session.execute(
            select(KeywordScanRun, JobRun)
            .join(
                JobRun,
                (JobRun.tenant_id == KeywordScanRun.tenant_id)
                & (JobRun.id == KeywordScanRun.job_id),
            )
            .where(
                KeywordScanRun.tenant_id == tenant_id,
                KeywordScanRun.mode == mode,
                KeywordScanRun.from_at == normalized_from,
                KeywordScanRun.to_at == normalized_to,
                JobRun.status.in_(("pending", "running", "retrying")),
            )
            .order_by(KeywordScanRun.created_at)
        ).all()
        reusable = next(
            (pair for pair in active if pair[0].rule_versions == snapshot),
            None,
        )
        if reusable is not None:
            return _scan_view(*reusable)

        scan_id = str(uuid.uuid4())
        job = JobRun(
            tenant_id=tenant_id,
            kind="keyword_scan",
            resource_type="keyword_scan",
            resource_id=scan_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=1,
            status="pending",
            attempt=0,
        )
        session.add(job)
        session.flush()
        scan = KeywordScanRun(
            tenant_id=tenant_id,
            id=scan_id,
            job_id=job.id,
            requested_by=member_id,
            mode=mode,
            from_at=normalized_from,
            to_at=normalized_to,
            rule_versions=snapshot,
        )
        session.add(scan)
        session.commit()
        return _scan_view(scan, job)


def get_keyword_scan(tenant_id: str, scan_id: str) -> dict[str, Any]:
    with db.session() as session:
        pair = session.execute(
            select(KeywordScanRun, JobRun)
            .join(
                JobRun,
                (JobRun.tenant_id == KeywordScanRun.tenant_id)
                & (JobRun.id == KeywordScanRun.job_id),
            )
            .where(
                KeywordScanRun.tenant_id == tenant_id,
                KeywordScanRun.id == scan_id,
            )
        ).first()
        if pair is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _SCAN_NOT_FOUND, status_code=404)
        return _scan_view(*pair)


def has_pending_keyword_scan() -> bool:
    current = now()
    with db.session() as session:
        return (
            session.execute(
                select(JobRun.id)
                .where(
                    JobRun.kind == "keyword_scan",
                    or_(
                        JobRun.status.in_(("pending", "retrying")),
                        (JobRun.status == "running")
                        & (JobRun.lease_until < current),
                    ),
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )


def _claim_keyword_scan() -> tuple[
    str,
    str,
    str,
    datetime,
    datetime,
    dict[str, Any],
    set[str],
    int,
    str,
] | None:
    while True:
        current = now()
        with db.session() as session:
            pair = session.execute(
                select(KeywordScanRun, JobRun)
                .join(
                    JobRun,
                    (JobRun.tenant_id == KeywordScanRun.tenant_id)
                    & (JobRun.id == KeywordScanRun.job_id),
                )
                .where(
                    JobRun.kind == "keyword_scan",
                    or_(
                        JobRun.status.in_(("pending", "retrying")),
                        (JobRun.status == "running")
                        & (JobRun.lease_until < current),
                    ),
                )
                .order_by(JobRun.created_at, JobRun.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            ).first()
            if pair is None:
                return None
            scan, job = pair
            if job.cancel_requested_at is not None:
                job_cancel_svc.finalize_cancelled_job(
                    session,
                    job,
                    scan,
                    reason_code="KEYWORD_SCAN_CANCELLED",
                )
                session.commit()
                continue
            job.status = "running"
            job.attempt += 1
            job.lease_generation += 1
            job.lease_until = current + _SCAN_LEASE
            job.next_retry_at = None
            job.version += 1
            if scan.started_at is None:
                scan.started_at = current
                scan.version += 1
            active_rule_ids = set(
                session.execute(
                    select(KeywordRule.id).where(
                        KeywordRule.tenant_id == scan.tenant_id,
                        KeywordRule.enabled.is_(True),
                    )
                ).scalars()
            )
            session.commit()
            return (
                scan.id,
                job.id,
                scan.tenant_id,
                scan.from_at,
                scan.to_at,
                dict(scan.rule_versions),
                active_rule_ids,
                job.lease_generation,
                scan.requested_by,
            )


def _finish_keyword_scan(
    *,
    scan_id: str,
    job_id: str,
    processed: int,
    succeeded: int,
    error_code: str | None,
    lease_generation: int,
) -> None:
    current = now()
    with db.session() as session:
        pair = session.execute(
            select(KeywordScanRun, JobRun)
            .join(
                JobRun,
                (JobRun.tenant_id == KeywordScanRun.tenant_id)
                & (JobRun.id == KeywordScanRun.job_id),
            )
            .where(KeywordScanRun.id == scan_id, JobRun.id == job_id)
            .with_for_update()
        ).first()
        if pair is None:
            return
        scan, job = pair
        if (
            job.status != "running"
            or job.lease_generation != lease_generation
        ):
            return
        if job.cancel_requested_at is not None:
            job_cancel_svc.finalize_cancelled_job(
                session,
                job,
                scan,
                reason_code="KEYWORD_SCAN_CANCELLED",
            )
            session.commit()
            return
        job.processed = max(processed, 0)
        job.succeeded = max(succeeded, 0)
        job.failed = 1 if error_code else 0
        job.error_code = error_code
        job.status = "failed" if error_code else "succeeded"
        job.lease_until = None
        job.next_retry_at = None
        job.version += 1
        scan.finished_at = current
        scan.version += 1
        if error_code is None:
            scan.last_success_watermark = scan.to_at
            job.result_resource_type = "keyword_scan"
            job.result_resource_id = scan.id
        session.commit()


def _renew_keyword_scan_lease(
    session: Session,
    *,
    tenant_id: str,
    job_id: str,
    lease_generation: int,
) -> bool:
    """Keep the current worker lease valid before its next durable hit write."""

    current = now()
    job = session.execute(
        select(JobRun)
        .where(
            JobRun.tenant_id == tenant_id,
            JobRun.id == job_id,
            JobRun.kind == "keyword_scan",
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        job is None
        or job.status != "running"
        or job.lease_generation != lease_generation
        or job.lease_until is None
        or job.lease_until < current
    ):
        return False
    if job.cancel_requested_at is not None:
        scan = session.execute(
            select(KeywordScanRun)
            .where(
                KeywordScanRun.tenant_id == tenant_id,
                KeywordScanRun.id == job.resource_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        job_cancel_svc.finalize_cancelled_job(
            session,
            job,
            scan,
            reason_code="KEYWORD_SCAN_CANCELLED",
        )
        session.commit()
        return False
    # 每条消息与续租在同一事务；接管者无法在本次命中提交前越过 Job 行锁。
    job.lease_until = current + _SCAN_LEASE
    job.version += 1
    return True


def _keyword_scan_message_batch(
    tenant_id: str,
    *,
    from_at: datetime,
    to_at: datetime,
    after_occurred_at: datetime | None,
    after_message_id: str | None,
) -> list[tuple[str, datetime]]:
    conditions = [
        Message.tenant_id == tenant_id,
        Message.kind == "text",
        Message.body.is_not(None),
        Message.occurred_at >= from_at,
        Message.occurred_at < to_at,
    ]
    if after_occurred_at is not None and after_message_id is not None:
        conditions.append(
            or_(
                Message.occurred_at > after_occurred_at,
                and_(
                    Message.occurred_at == after_occurred_at,
                    Message.id > after_message_id,
                ),
            )
        )
    # 每批只保留有限游标行；高流量租户不会把整段 24 小时消息 ID 一次载入内存。
    with db.session() as session:
        return list(
            session.execute(
                select(Message.id, Message.occurred_at)
                .where(*conditions)
                .order_by(Message.occurred_at, Message.id)
                .limit(_SCAN_MESSAGE_BATCH_SIZE)
            )
            .tuples()
            .all()
        )


def process_next_keyword_scan() -> bool:
    """Claim and process one bounded scan, committing each examined message separately."""

    claim = _claim_keyword_scan()
    if claim is None:
        return False
    (
        scan_id,
        job_id,
        tenant_id,
        from_at,
        to_at,
        snapshot,
        active_rule_ids,
        lease_generation,
        requested_by,
    ) = claim
    with db.session() as session:
        tenant = session.get(Tenant, tenant_id)
        requester = session.get(Membership, (tenant_id, requested_by))
        requester_allowed = bool(
            tenant
            and tenant.status == "active"
            and requester
            and requester.status == "active"
            and "keyword_scan.run"
            in permissions(session, tenant_id, requested_by)
        )
    if not requester_allowed:
        _finish_keyword_scan(
            scan_id=scan_id,
            job_id=job_id,
            processed=0,
            succeeded=0,
            error_code="keyword_scan_permission_revoked",
            lease_generation=lease_generation,
        )
        return True
    processed = 0
    succeeded = 0
    try:
        after_occurred_at: datetime | None = None
        after_message_id: str | None = None
        while True:
            batch = _keyword_scan_message_batch(
                tenant_id,
                from_at=from_at,
                to_at=to_at,
                after_occurred_at=after_occurred_at,
                after_message_id=after_message_id,
            )
            if not batch:
                break
            for message_id, _ in batch:
                with db.session() as session:
                    if not _renew_keyword_scan_lease(
                        session,
                        tenant_id=tenant_id,
                        job_id=job_id,
                        lease_generation=lease_generation,
                    ):
                        # 已被新 generation 接管的 worker 不能再写任何关键词事实或 Job 终态。
                        return True
                    message = session.execute(
                        select(Message).where(
                            Message.tenant_id == tenant_id,
                            Message.id == message_id,
                            Message.occurred_at >= from_at,
                            Message.occurred_at < to_at,
                        )
                    ).scalar_one()
                    _record_snapshot_hits(
                        session,
                        message,
                        snapshot,
                        active_rule_ids,
                    )
                    session.commit()
                processed += 1
                succeeded += 1
            after_message_id, after_occurred_at = batch[-1]
    except Exception:
        _finish_keyword_scan(
            scan_id=scan_id,
            job_id=job_id,
            processed=processed,
            succeeded=succeeded,
            error_code="keyword_scan_failed",
            lease_generation=lease_generation,
        )
        return True
    _finish_keyword_scan(
        scan_id=scan_id,
        job_id=job_id,
        processed=processed,
        succeeded=succeeded,
        error_code=None,
        lease_generation=lease_generation,
    )
    return True


def list_keyword_rules(
    tenant_id: str,
    *,
    q: str | None,
    enabled: bool | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions = []
    if enabled is not None:
        conditions.append(KeywordRule.enabled == enabled)
    if q:
        conditions.append(KeywordRule.phrase.like(f"%{q.strip()}%"))
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session,
            KeywordRule,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions,
        )
        return [_rule_view(row) for row in rows], next_cursor


def get_keyword_rule(tenant_id: str, rule_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(KeywordRule).where(
                KeywordRule.tenant_id == tenant_id,
                KeywordRule.id == rule_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _RULE_NOT_FOUND, status_code=404)
        return _rule_view(row)


def create_keyword_rule(
    tenant_id: str,
    member_id: str,
    *,
    phrase: str,
    mode: str,
    enabled: bool,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    normalized_phrase = phrase.strip()
    if not normalized_phrase or len(normalized_phrase) > 200:
        raise ServiceError("INVALID_REQUEST", "关键词无效", status_code=400)
    if mode not in {"exact", "contains"}:
        raise ServiceError("INVALID_REQUEST", "匹配模式无效", status_code=400)
    hash_value = _request_hash(
        phrase=normalized_phrase,
        mode=mode,
        enabled=enabled,
    )
    with db.session() as session:
        for attempt in range(2):
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="keyword_rule.create",
                key=idempotency_key,
                request_hash=hash_value,
                conflict_message=_IDEMPOTENCY_CONFLICT,
            )
            if existing is not None:
                row = session.get(KeywordRule, (tenant_id, existing.resource_id))
                if row is None:
                    raise ServiceError(INTERNAL, "幂等记录指向的资源不存在", status_code=500)
                return _rule_view(row), False

            row = KeywordRule(
                tenant_id=tenant_id,
                phrase=normalized_phrase,
                mode=mode,
                enabled=enabled,
                rule_version=1,
                created_by=member_id,
            )
            session.add(row)
            session.flush()
            _add_version(session, row, created_by=member_id)
            session.add(
                IdempotencyRecord(
                    tenant_id=tenant_id,
                    actor_type="member",
                    actor_id=member_id,
                    operation="keyword_rule.create",
                    key=idempotency_key,
                    request_hash=hash_value,
                    resource_id=row.id,
                    http_status=201,
                    expires_at=now() + timedelta(hours=24),
                )
            )
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                if not is_idempotency_scope_conflict(exc):
                    raise
                existing = find_idempotency_record(
                    session,
                    tenant_id=tenant_id,
                    member_id=member_id,
                    operation="keyword_rule.create",
                    key=idempotency_key,
                    request_hash=hash_value,
                    conflict_message=_IDEMPOTENCY_CONFLICT,
                    current=True,
                )
                if existing is not None:
                    row = session.get(KeywordRule, (tenant_id, existing.resource_id))
                    if row is not None:
                        return _rule_view(row), False
                    raise ServiceError(
                        INTERNAL, "幂等记录指向的资源不存在", status_code=500
                    ) from exc
                # 过期记录已被 helper 删除但还在本事务里：先提交删除，再只重试一次创建。
                session.commit()
                if attempt == 0:
                    continue
                # 预算耗尽仍拿不到可回放赢家：不伪装成 409，交回既有 5xx 处理。
                raise
            return _rule_view(row), True
        # 两轮循环要么返回、要么在 except 里抛出；到这里说明内部状态不一致。
        raise RuntimeError("keyword_rule.create 幂等重试预算耗尽但仍无赢家")


def patch_keyword_rule(
    tenant_id: str,
    member_id: str,
    rule_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(KeywordRule)
            .where(KeywordRule.tenant_id == tenant_id, KeywordRule.id == rule_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _RULE_NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "关键词规则版本冲突", status_code=409)
        versioned_change = False
        if "phrase" in changes:
            phrase = changes["phrase"].strip()
            if phrase != row.phrase:
                row.phrase = phrase
                versioned_change = True
        if "mode" in changes and changes["mode"] != row.mode:
            row.mode = changes["mode"]
            versioned_change = True
        if "enabled" in changes:
            row.enabled = changes["enabled"]
        if versioned_change:
            row.rule_version += 1
            _add_version(session, row, created_by=member_id)
        row.version += 1
        session.commit()
        return _rule_view(row)


def disable_keyword_rule(
    tenant_id: str,
    rule_id: str,
    *,
    expected_version: int,
) -> None:
    with db.session() as session:
        row = session.execute(
            select(KeywordRule)
            .where(KeywordRule.tenant_id == tenant_id, KeywordRule.id == rule_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _RULE_NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "关键词规则版本冲突", status_code=409)
        if row.enabled:
            row.enabled = False
            row.version += 1
            session.commit()
