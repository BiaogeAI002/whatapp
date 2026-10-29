"""作业读取与同步完成落行（F21 API21 读取面子集，SM12.job）。

同步完成的发放类作业不做假 worker：与领域写入共用调用方事务，直接落 succeeded
终态行。对外一律按契约 Job DTO 拼装——id 始终是 job_id；resource/result_resource
给出领域类型+ID+读取 URL；status_url 固定 /api/v1/jobs/{id}（tenant 作业口径）。
"""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError, iso

_JOB_NOT_FOUND_MSG = "作业不存在"
_CURSOR_INVALID = "cursor 无效或已失效"
_CURSOR_VERSION = 1

# resource 类型 → 读取 URL 模板：resource.url 必须落到真实可读路由。
# invitation 对应 GET /members/invitations/{id}（T02-P3 契约补口新增的脱敏详情面）
_RESOURCE_URL_TEMPLATES = {
    "invitation": "/api/v1/members/invitations/{}",
    "contact_import": "/api/v1/contact-imports/{}",
    "export": "/api/v1/exports/{}",
    "file": "/api/v1/files/{}",
}


def _ref(resource_type: str, resource_id: str) -> dict[str, str | None]:
    ref: dict[str, str | None] = {"type": resource_type, "id": resource_id}
    template = _RESOURCE_URL_TEMPLATES.get(resource_type)
    if template is not None:
        ref["url"] = template.format(resource_id)
    return ref


def _view(run: JobRun) -> dict[str, Any]:
    """Job DTO 白名单（OPENAPI-31 Job）：不序列化 tenant_id/发起人/租约列。"""
    return {
        "id": run.id,
        "kind": run.kind,
        "status": run.status,
        "processed": run.processed,
        "succeeded": run.succeeded,
        "failed": run.failed,
        "resource": _ref(run.resource_type, run.resource_id),
        "result_resource": (
            _ref(run.result_resource_type, run.result_resource_id)
            if run.result_resource_type and run.result_resource_id
            else None
        ),
        "error_code": run.error_code,
        "created_at": iso(run.created_at),
        "status_url": f"/api/v1/jobs/{run.id}",
        "version": run.version,
        "retry_of_job_id": run.retry_of_job_id,
        "cancel_requested_at": (
            iso(run.cancel_requested_at)
            if run.cancel_requested_at is not None
            else None
        ),
    }


def complete_job(
    session: Session,
    tenant_id: str,
    initiator_id: str,
    *,
    kind: str,
    resource_type: str,
    resource_id: str,
    expected_resource_version: int,
    initiator_type: str = "member",
) -> dict[str, Any]:
    """同事务落一条 succeeded 作业行：发放邀请、重置通知这类同步工作保持契约 Job 形状
    （processed=succeeded=1、无失败计数、无租约），与领域 INSERT 一起提交或一起回滚。
    通知类作业（kind=password_reset_notice）只记账不投递：邮件/短信外发通道 DEC07
    仍 pending，见 docs/delivery/LOGGING-GAP-REPORT.md #8——本轮落意图行即止，
    不伪造投递状态；且匿名 O 面通知作业归属系统身份（调用方传
    initiator_type="system"，initiator_id 保留目标 user_id 作追溯）——O 面请求
    没有会话成员可记账，不能冒充 member（member 语义 = memberships.id 发起）。"""
    run = JobRun(
        tenant_id=tenant_id,
        kind=kind,
        resource_type=resource_type,
        resource_id=resource_id,
        initiator_type=initiator_type,
        initiator_id=initiator_id,
        expected_resource_version=expected_resource_version,
        status="succeeded",
        processed=1,
        succeeded=1,
        failed=0,
        attempt=1,
    )
    session.add(run)
    session.flush()
    return _view(run)


def get_job(tenant_id: str, job_id: str) -> dict[str, Any]:
    """按租户收口的作业读取：他租户/不存在统一 404，防跨租户枚举。"""
    with db.session() as session:
        run = session.execute(
            select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
        ).scalar_one_or_none()
        if run is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND_MSG, status_code=404)
        return _view(run)


def _validation(message: str) -> ServiceError:
    return ServiceError(VALIDATION_FAILED, message, status_code=422)


def _normalize_time(value: datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise _validation(f"{field} 必须包含时区")
    return value.astimezone(UTC).replace(tzinfo=None)


def _cursor_fingerprint(
    tenant_id: str,
    *,
    status: str | None,
    kind: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "status": status,
            "kind": kind,
            "from": from_at.isoformat() if from_at is not None else None,
            "to": to_at.isoformat() if to_at is not None else None,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _encode_cursor(
    *,
    created_at: datetime,
    anchor_id: str,
    fingerprint: str,
) -> str:
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "created_at": created_at.replace(tzinfo=UTC).isoformat(),
            "anchor": anchor_id,
            "filters": fingerprint,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(
            padded.encode("ascii"),
            altchars=b"-_",
            validate=True,
        )
        payload = json.loads(raw)
        if (
            not isinstance(payload, dict)
            or payload.get("v") != _CURSOR_VERSION
            or not isinstance(payload.get("created_at"), str)
            or not isinstance(payload.get("anchor"), str)
            or not isinstance(payload.get("filters"), str)
        ):
            raise ValueError
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None:
            raise ValueError
        anchor = str(uuid.UUID(payload["anchor"]))
        fingerprint = payload["filters"]
        if len(fingerprint) != 64:
            raise ValueError
        return (
            created_at.astimezone(UTC).replace(tzinfo=None),
            anchor,
            fingerprint,
        )
    except (
        binascii.Error,
        UnicodeDecodeError,
        ValueError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(
            INVALID_REQUEST,
            _CURSOR_INVALID,
            status_code=400,
        ) from exc


def list_jobs(
    tenant_id: str,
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

    conditions = [JobRun.tenant_id == tenant_id]
    if status is not None:
        conditions.append(JobRun.status == status)
    if kind is not None:
        conditions.append(JobRun.kind == kind)
    if normalized_from is not None:
        conditions.append(JobRun.created_at >= normalized_from)
    if normalized_to is not None:
        conditions.append(JobRun.created_at <= normalized_to)

    fingerprint = _cursor_fingerprint(
        tenant_id,
        status=status,
        kind=kind,
        from_at=normalized_from,
        to_at=normalized_to,
    )

    with db.session() as session:
        statement = select(JobRun).where(*conditions)
        if cursor is not None:
            anchor_time, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise ServiceError(
                    INVALID_REQUEST,
                    _CURSOR_INVALID,
                    status_code=400,
                )
            anchor_exists = session.execute(
                select(JobRun.id).where(
                    *conditions,
                    JobRun.id == anchor_id,
                    JobRun.created_at == anchor_time,
                )
            ).scalar_one_or_none()
            if anchor_exists is None:
                raise ServiceError(
                    INVALID_REQUEST,
                    _CURSOR_INVALID,
                    status_code=400,
                )
            statement = statement.where(
                or_(
                    JobRun.created_at < anchor_time,
                    and_(
                        JobRun.created_at == anchor_time,
                        JobRun.id < anchor_id,
                    ),
                )
            )

        rows = list(
            session.execute(
                statement.order_by(
                    JobRun.created_at.desc(),
                    JobRun.id.desc(),
                ).limit(limit + 1)
            )
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(
                created_at=page[-1].created_at,
                anchor_id=page[-1].id,
                fingerprint=fingerprint,
            )
            if len(rows) > limit and page
            else None
        )
        return [_view(row) for row in page], next_cursor


def cancel_pending_job(
    tenant_id: str,
    job_id: str,
    *,
    expected_version: int,
) -> dict[str, Any]:
    """Cancel one unleased pending Job under a tenant-bound row lock."""

    with db.session() as session:
        run = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        if run is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND_MSG, status_code=404)
        if run.version != expected_version:
            raise ServiceError(
                VERSION_CONFLICT,
                "作业版本已变化",
                status_code=409,
            )
        if run.status != "pending" or run.lease_until is not None:
            raise ServiceError(
                STATE_CONFLICT,
                "只有未领取的等待中作业可以取消",
                status_code=409,
            )
        run.status = "cancelled"
        run.version += 1
        session.flush()
        session.commit()
        return _view(run)
