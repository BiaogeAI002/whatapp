"""作业读取与同步完成落行（F21 API21 读取面子集，SM12.job）。

同步完成的发放类作业不做假 worker：与领域写入共用调用方事务，直接落 succeeded
终态行。对外一律按契约 Job DTO 拼装——id 始终是 job_id；resource/result_resource
给出领域类型+ID+读取 URL；status_url 固定 /api/v1/jobs/{id}（tenant 作业口径）。
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError, iso

_JOB_NOT_FOUND_MSG = "作业不存在"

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
