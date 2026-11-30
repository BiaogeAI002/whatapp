"""P-only global Platform Job list and detail reads."""

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import db
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.audit_logs.service import (
    _decode_cursor,
    _encode_cursor,
    _invalid,
    _normalize_time,
    _validation,
)
from app.modules.identity.services.common import ServiceError
from app.modules.operations import restore_job
from app.modules.platform_jobs.models import PlatformJobRun
from app.modules.platform_jobs.schemas import OpsRestoreEvidenceView

_NOT_FOUND = "平台作业不存在"
DOMAIN_VERIFICATION_KIND = "domain_verification"


def _ref(resource_type: str | None, resource_id: str | None) -> dict[str, Any] | None:
    if resource_type is None or resource_id is None:
        return None
    # 当前没有通用的 P-readable 资源路由；只返回资源标识，不伪造链接。
    return {
        "type": resource_type,
        "id": resource_id,
        "url": None,
    }


def job_view(
    row: PlatformJobRun,
    *,
    has_retry_child: bool = False,
    evidence: dict[str, Any] | OpsRestoreEvidenceView | None = None,
) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "processed": row.processed,
        "succeeded": row.succeeded,
        "failed": row.failed,
        "resource": _ref(row.resource_type, row.resource_id),
        "result_resource": _ref(
            row.result_resource_type,
            row.result_resource_id,
        ),
        "error_code": row.error_code,
        "created_at": row.created_at.isoformat(),
        "status_url": f"/api/v1/platform-jobs/{row.id}",
        "version": row.version,
        "retry_of_job_id": row.retry_of_job_id,
        "cancel_requested_at": (
            row.cancel_requested_at.isoformat()
            if row.cancel_requested_at is not None
            else None
        ),
        "has_retry_child": has_retry_child,
        "evidence": evidence,
    }


def _read_ops_restore_evidence(row: PlatformJobRun) -> OpsRestoreEvidenceView | None:
    """Detail-only: parse evidence for kind=ops_restore; any problem yields null."""

    if row.kind != restore_job.OPS_RESTORE_KIND:
        return None
    from app.core.config import Settings

    raw = restore_job.read_evidence(
        Settings().ops_restore_evidence_dir,
        row.id,
    )
    if raw is None:
        return None
    try:
        return OpsRestoreEvidenceView.model_validate(raw)
    except ValueError:
        return None


def find_active_domain_job(
    session: Session,
    *,
    domain_id: str,
    expected_version: int,
) -> PlatformJobRun | None:
    """Return the active verification for a domain version; caller holds domain lock."""

    return session.execute(
        select(PlatformJobRun)
        .where(
            PlatformJobRun.kind == DOMAIN_VERIFICATION_KIND,
            PlatformJobRun.resource_type == "domain",
            PlatformJobRun.resource_id == domain_id,
            PlatformJobRun.expected_resource_version == expected_version,
            PlatformJobRun.status.in_(("pending", "running", "retrying")),
        )
        .order_by(PlatformJobRun.created_at.desc(), PlatformJobRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _fingerprint(
    *,
    status: str | None,
    kind: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
) -> str:
    payload = json.dumps(
        {
            "scope": "platform_jobs",
            "status": status,
            "kind": kind,
            "from": from_at.isoformat() if from_at is not None else None,
            "to": to_at.isoformat() if to_at is not None else None,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def list_platform_jobs(
    *,
    status: str | None,
    kind: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    normalized_from = _normalize_time(from_at, "from")
    normalized_to = _normalize_time(to_at, "to")
    if (
        normalized_from is not None
        and normalized_to is not None
        and normalized_from > normalized_to
    ):
        raise _validation("from 不能晚于 to")

    normalized_kind = kind.strip() if kind is not None and kind.strip() else None
    conditions: list[Any] = []
    if status is not None:
        conditions.append(PlatformJobRun.status == status)
    if normalized_kind is not None:
        conditions.append(PlatformJobRun.kind == normalized_kind)
    if normalized_from is not None:
        conditions.append(PlatformJobRun.created_at >= normalized_from)
    if normalized_to is not None:
        conditions.append(PlatformJobRun.created_at <= normalized_to)

    fingerprint = _fingerprint(
        status=status,
        kind=normalized_kind,
        from_at=normalized_from,
        to_at=normalized_to,
    )
    with db.session() as session:
        if cursor is not None:
            anchor_time, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise _invalid("cursor 无效或已失效", status_code=400)
            anchor_exists = session.execute(
                select(PlatformJobRun.id).where(
                    *conditions,
                    PlatformJobRun.id == anchor_id,
                    PlatformJobRun.created_at == anchor_time,
                )
            ).scalar_one_or_none()
            if anchor_exists is None:
                raise _invalid("cursor 无效或已失效", status_code=400)
            conditions.append(
                or_(
                    PlatformJobRun.created_at < anchor_time,
                    and_(
                        PlatformJobRun.created_at == anchor_time,
                        PlatformJobRun.id < anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                select(PlatformJobRun)
                .where(*conditions)
                .order_by(
                    PlatformJobRun.created_at.desc(),
                    PlatformJobRun.id.desc(),
                )
                .limit(limit + 1)
            ).scalars()
        )
        page = rows[:limit]
        page_ids = [row.id for row in page]
        retry_sources = (
            set(
                session.execute(
                    select(PlatformJobRun.retry_of_job_id).where(
                        PlatformJobRun.retry_of_job_id.in_(page_ids)
                    )
                ).scalars()
            )
            if page_ids
            else set()
        )
        next_cursor = (
            _encode_cursor(
                created_at=page[-1].created_at,
                anchor_id=page[-1].id,
                fingerprint=fingerprint,
            )
            if page and len(rows) > limit
            else None
        )
        return [
            job_view(
                row,
                has_retry_child=row.id in retry_sources,
            )
            for row in page
        ], next_cursor


def get_platform_job(job_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.get(PlatformJobRun, job_id)
        if row is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                _NOT_FOUND,
                status_code=404,
            )
        has_retry_child = (
            session.execute(
                select(PlatformJobRun.id)
                .where(PlatformJobRun.retry_of_job_id == row.id)
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )
        return job_view(
            row,
            has_retry_child=has_retry_child,
            evidence=_read_ops_restore_evidence(row),
        )
