"""F07.03 translation service：创建、查询、人工确认与执行。

原文只作为快照保存在 translation_jobs.source_text；本模块从不 UPDATE messages，
也从不调用发送流程。成功译文必须人工 confirm 后才算可用于发送。
"""

import time
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app import db
from app.core.config import Settings
from app.core.errors import (
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    TRANSLATION_PROVIDER_UNAVAILABLE,
)
from app.modules.conversations.models import Message
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.translations import schemas as sch
from app.modules.translations.models import TranslationJob
from app.modules.translations.provider import (
    TranslationError,
    TranslationTimeout,
    build_provider,
)

_NOT_FOUND = "翻译任务不存在"


def _unavailable() -> ServiceError:
    return ServiceError(
        TRANSLATION_PROVIDER_UNAVAILABLE,
        "未配置可用的翻译供应商，翻译能力未启用",
        status_code=409,
    )


def _view(row: TranslationJob) -> dict[str, Any]:
    return sch.TranslationView(
        job_id=row.job_id,
        message_id=row.message_id,
        source_channel=row.source_channel,
        target_locale=row.target_locale,
        translated_text=(
            row.translated_text if row.status == "succeeded" else None
        ),
        provider=row.provider,
        status=row.status,  # type: ignore[arg-type]
        error_code=row.error_code,
        confirmed_at=iso(row.confirmed_at) if row.confirmed_at else None,
        created_at=iso(row.created_at),
        version=row.version,
    ).model_dump()


def _find_existing(
    session,
    tenant_id: str,
    message_id: str,
    source_channel: str,
    target_locale: str,
    *,
    lock: bool = False,
):
    """读取自然键行；lock=True 时用锁定读绕过快照看到并发赢家。"""

    statement = select(TranslationJob).where(
        TranslationJob.tenant_id == tenant_id,
        TranslationJob.message_id == message_id,
        TranslationJob.source_channel == source_channel,
        TranslationJob.target_locale == target_locale,
    )
    if lock:
        statement = statement.with_for_update()
    return session.execute(statement).scalar_one_or_none()


def _reopen_failed(
    session,
    row: TranslationJob,
    member_id: str,
    provider_name: str,
) -> None:
    """failed 行原地重开：新 job_id/新 JobRun，旧 JobRun 保持失败历史。"""

    new_job_id = str(uuid.uuid4())
    session.add(
        JobRun(
            tenant_id=row.tenant_id,
            id=new_job_id,
            kind="translation",
            resource_type="translation",
            resource_id=row.id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=0,
            status="pending",
            attempt=0,
        )
    )
    row.job_id = new_job_id
    row.status = "pending"
    row.translated_text = None
    row.error_code = None
    row.provider = provider_name
    row.requested_by = member_id
    row.version += 1


_CONFLICT_ERRNOS = frozenset({1062, 1213})
_CREATE_ATTEMPTS = 4


def _retryable(exc: Exception) -> bool:
    orig = getattr(exc, "orig", None)
    errno = getattr(orig, "args", [None])[0] if orig is not None else None
    return errno in _CONFLICT_ERRNOS


def _create_once(
    tenant_id: str,
    member_id: str,
    message_id: str,
    target_locale: str,
    source_channel: str,
    provider,
) -> dict[str, Any]:
    with db.session() as session:
        message = session.get(Message, (tenant_id, message_id))
        if message is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "消息不存在", status_code=404)
        if not (message.body or "").strip():
            raise ServiceError(
                STATE_CONFLICT,
                "该消息没有可翻译的文本",
                status_code=409,
            )

        existing = _find_existing(
            session,
            tenant_id,
            message_id,
            source_channel,
            target_locale,
        )
        if existing is not None:
            if existing.status == "failed":
                # identity map 里的旧对象不会被普通锁定读回填；populate_existing
                # 强制用锁后读到的最新行覆盖，避免 T2 仍看到 failed 再开一条 JobRun。
                locked = session.execute(
                    select(TranslationJob)
                    .where(
                        TranslationJob.tenant_id == tenant_id,
                        TranslationJob.id == existing.id,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                ).scalar_one()
                if locked.status == "failed":
                    _reopen_failed(session, locked, member_id, provider.name)
                    session.commit()
                existing = locked
            return _view(existing)

        translation_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())
        try:
            # 只用保存点回滚本次插入；外层 session 里调用方已有写入不能被整段扔掉。
            with session.begin_nested():
                session.add(
                    JobRun(
                        tenant_id=tenant_id,
                        id=job_id,
                        kind="translation",
                        resource_type="translation",
                        resource_id=translation_id,
                        initiator_type="member",
                        initiator_id=member_id,
                        expected_resource_version=0,
                        status="pending",
                        attempt=0,
                    )
                )
                session.add(
                    TranslationJob(
                        tenant_id=tenant_id,
                        id=translation_id,
                        job_id=job_id,
                        message_id=message_id,
                        source_channel=source_channel,
                        target_locale=target_locale,
                        source_text=message.body,
                        provider=provider.name,
                        status="pending",
                        requested_by=member_id,
                    )
                )
                session.flush()
        except (IntegrityError, OperationalError):
            # 冲突/死锁一律回滚本次尝试；由外层换新 session 有界重试。
            # 绝不在保存点刚回滚后原地 SELECT ... FOR UPDATE（锁交叉会 1213）。
            session.rollback()
            raise
        try:
            session.commit()
        except (IntegrityError, OperationalError):
            session.rollback()
            raise
        return _view(
            session.execute(
                select(TranslationJob).where(
                    TranslationJob.tenant_id == tenant_id,
                    TranslationJob.job_id == job_id,
                )
            ).scalar_one()
        )


def create_translation(
    tenant_id: str,
    member_id: str,
    message_id: str,
    target_locale: str,
    *,
    source_channel: str = "whatsapp",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """能力未启用时先拒绝（409），绝不落半截任务；重复请求复用同一任务。"""

    provider = build_provider(settings or Settings())
    if provider is None:
        raise _unavailable()

    last_error: Exception | None = None
    for attempt in range(_CREATE_ATTEMPTS):
        try:
            return _create_once(
                tenant_id,
                member_id,
                message_id,
                target_locale,
                source_channel,
                provider,
            )
        except (IntegrityError, OperationalError) as exc:
            if not _retryable(exc):
                raise
            last_error = exc
            time.sleep(0.01 * (attempt + 1))
    # 有界重试后仍冲突：用新 session 的普通读回查已提交赢家（无锁）。
    with db.session() as session:
        winner = _find_existing(
            session,
            tenant_id,
            message_id,
            source_channel,
            target_locale,
        )
        if winner is not None:
            return _view(winner)
    assert last_error is not None
    raise last_error


def get_translation(tenant_id: str, job_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(TranslationJob).where(
                TranslationJob.tenant_id == tenant_id,
                TranslationJob.job_id == job_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def confirm_translation(
    tenant_id: str,
    member_id: str,
    job_id: str,
) -> dict[str, Any]:
    """仅成功译文可确认；确认只置确认位，不发送、不覆盖原文。"""

    with db.session() as session:
        row = session.execute(
            select(TranslationJob)
            .where(
                TranslationJob.tenant_id == tenant_id,
                TranslationJob.job_id == job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.confirmed_at is not None:
            return _view(row)
        if row.status != "succeeded":
            raise ServiceError(
                STATE_CONFLICT,
                "只有翻译成功的任务可以确认",
                status_code=409,
            )
        row.confirmed_by = member_id
        row.confirmed_at = now()
        row.version += 1
        session.commit()
        return _view(row)


def _finish(
    row: TranslationJob,
    run: JobRun | None,
    *,
    status: str,
    translated_text: str | None,
    provider: str | None,
    error_code: str | None,
) -> None:
    row.status = status
    row.translated_text = translated_text
    row.provider = provider or row.provider
    row.error_code = error_code
    row.version += 1
    if run is not None:
        run.status = "succeeded" if status == "succeeded" else "failed"
        run.processed = 1
        run.succeeded = 1 if status == "succeeded" else 0
        run.failed = 0 if status == "succeeded" else 1
        run.error_code = error_code
        run.lease_until = None


def process_translation(
    tenant_id: str,
    job_id: str,
    *,
    settings: Settings | None = None,
) -> bool:
    """执行一条翻译任务；失败只落 failed，原文与消息保持不变。"""

    with db.session() as session:
        row = session.execute(
            select(TranslationJob)
            .where(
                TranslationJob.tenant_id == tenant_id,
                TranslationJob.job_id == job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            # 擦除可能只留下 JobRun：必须置终态，否则 worker 每轮重领队首卡死。
            orphan = session.get(JobRun, (tenant_id, job_id), with_for_update=True)
            if orphan is None:
                return False
            orphan.status = "failed"
            orphan.error_code = "RESOURCE_ERASED"
            orphan.processed = 1
            orphan.failed = 1
            orphan.lease_until = None
            session.commit()
            return True
        if row.status in ("succeeded", "failed"):
            return False
        run = session.get(JobRun, (tenant_id, job_id), with_for_update=True)
        if run is not None:
            run.status = "running"
            run.attempt += 1

        provider = build_provider(settings or Settings())
        if provider is None:
            _finish(
                row,
                run,
                status="failed",
                translated_text=None,
                provider=None,
                error_code=TRANSLATION_PROVIDER_UNAVAILABLE,
            )
            session.commit()
            return True
        try:
            translated = provider.translate(row.source_text, row.target_locale)
        except TranslationTimeout as exc:
            _finish(
                row,
                run,
                status="failed",
                translated_text=None,
                provider=provider.name,
                error_code=exc.code,
            )
        except TranslationError as exc:
            _finish(
                row,
                run,
                status="failed",
                translated_text=None,
                provider=provider.name,
                error_code=exc.code,
            )
        except Exception:  # noqa: BLE001 - 供应商异常不得泄露成 500
            _finish(
                row,
                run,
                status="failed",
                translated_text=None,
                provider=provider.name,
                error_code="TRANSLATION_PROVIDER_ERROR",
            )
        else:
            _finish(
                row,
                run,
                status="succeeded",
                translated_text=translated,
                provider=provider.name,
                error_code=None,
            )
        session.commit()
        return True
