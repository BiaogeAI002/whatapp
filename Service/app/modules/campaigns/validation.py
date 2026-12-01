"""Best-effort campaign validation worker for F11.01-A."""

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.campaigns.models import (
    Campaign,
    CampaignRecipient,
    CampaignValidation,
)
from app.modules.contact_imports.models import ContactImportRow
from app.modules.contacts.models import ConsentEvent
from app.modules.contacts.service import mask_phone
from app.modules.conversations.models import Contact
from app.modules.identity.models import JobRun, Membership, User
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, rowcount

_AUDIENCE_LIMIT = 10_000
# 已暂停/已取消：领取后不得继续处理，也不得把状态改回去。
_INACTIVE_STATUSES = frozenset({"paused", "cancelled"})
_LEASE_SECONDS = 60
# 受众上限 10000，单次校验可能超过一个租约；按 ~1/3 租约续期，`--status` 的
# expired_leases 才恢复成真正的「worker 死了」信号，而不是「这次校验比较久」。
_LEASE_RENEW_SECONDS = 20

logger = logging.getLogger(__name__)


def _now() -> datetime:
    """validation 执行时点：单次取值，供生效过滤与边界测试注入。"""

    return datetime.now(UTC).replace(tzinfo=None)



class _LeaseLost(Exception):
    """本次处理已不持有该作业：lease_generation/status 变了。

    丢了单必须立刻中止且**不写终态**——旧持有者写 succeeded/failed 都会污染
    赢家的结果行（终态污染，不是双计算）。`stage` 区分是在续期时发现的还是
    在终态写时发现的，便于取证。
    """

    def __init__(self, stage: str) -> None:
        super().__init__(stage)
        self.stage = stage


def _renew_lease(
    *,
    tenant_id: str,
    job_id: str,
    generation: int,
    campaign_id: str,
) -> bool:
    """Renew this worker's own lease on a separate, immediately committed connection.

    续期必须对 `--status`（另一条连接）可见，所以不能写进主事务：主事务提交前
    的写入对外不可见。反过来，主事务也刻意不锁 job 行，否则这个独立的 UPDATE
    会一直等行锁（实测：`FOR UPDATE` 持有期间，另一连接的 UPDATE 阻塞到
    `innodb_lock_wait_timeout`）。租约 CAS 用 `lease_generation` 表达，和领取
    路径同语义。

    返回值区分两种失败：瞬时 DB 错误返回 False（20s 后重试即可）；CAS 不中
    （generation/status 变了）抛 `_LeaseLost`，调用方必须立即中止且不写终态。
    """
    current = datetime.now(UTC).replace(tzinfo=None)
    try:
        with db.session() as session:
            result = session.execute(
                update(JobRun)
                .where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.id == job_id,
                    JobRun.lease_generation == generation,
                    JobRun.status == "running",
                )
                .values(lease_until=current + timedelta(seconds=_LEASE_SECONDS))
                .execution_options(synchronize_session=False)
            )
            session.commit()
    except SQLAlchemyError:
        logger.warning(
            "campaign validation lease renewal failed",
            exc_info=True,
            extra={
                "event": "worker_lease_renewal_failed",
                "job_id": job_id,
                "campaign_id": campaign_id,
            },
        )
        return False
    if rowcount(result) != 1:
        raise _LeaseLost("renewal")
    logger.info(
        "campaign validation lease renewed",
        extra={
            "event": "worker_lease_renewed",
            "job_id": job_id,
            "campaign_id": campaign_id,
            "lease_seconds": _LEASE_SECONDS,
        },
    )
    return True


def _validation_token(
    secret: str,
    *,
    validation_id: str,
    campaign_id: str,
    campaign_version: int,
    config_hash: str,
    expires_at: datetime,
) -> str:
    payload = json.dumps(
        {
            "v": 1,
            "validation_id": validation_id,
            "campaign_id": campaign_id,
            "campaign_version": campaign_version,
            "config_hash": config_hash,
            "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"{payload.decode()}.{signature}"


def validation_token(
    *,
    validation_id: str,
    campaign_id: str,
    campaign_version: int,
    config_hash: str,
    expires_at: datetime,
) -> str:
    settings = Settings()
    try:
        secret = settings.signing_secret
    except ValueError as exc:
        raise ServiceError(
            "SERVICE_UNAVAILABLE",
            "验证 token 签名密钥未配置",
            status_code=503,
        ) from exc
    return _validation_token(
        secret,
        validation_id=validation_id,
        campaign_id=campaign_id,
        campaign_version=campaign_version,
        config_hash=config_hash,
        expires_at=expires_at,
    )


def _value_for_contact(
    contact: Contact,
    *,
    source: str,
    source_row: ContactImportRow | None,
) -> str | None:
    if source == "recipient.display_name":
        return contact.display_name
    if source == "recipient.phone_masked":
        return mask_phone(contact.phone_e164)
    if source.startswith("recipient.variables."):
        key = source.split(".", 2)[2]
        if source_row is None:
            return None
        value = source_row.variables.get(key)
        return value if isinstance(value, str) and value else None
    return None


def _claim_next_validation() -> tuple[str, str, str, int, int] | None:
    with db.session() as session:
        current = datetime.now(UTC).replace(tzinfo=None)
        job = session.execute(
            select(JobRun)
            .where(
                JobRun.kind == "campaign_validate",
                (JobRun.status == "pending")
                | (
                    (JobRun.status == "running")
                    & (
                        JobRun.lease_until.is_(None)
                        | (JobRun.lease_until <= current)
                    )
                ),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        if job is None:
            return None
        job.status = "running"
        job.attempt += 1
        job.lease_generation += 1
        job.lease_until = current + timedelta(seconds=_LEASE_SECONDS)
        session.commit()
        return (
            job.tenant_id,
            job.id,
            job.resource_id,
            job.expected_resource_version,
            job.lease_generation,
        )


def _recipient_conditions(tenant_id: str, audience: dict[str, Any]):
    conditions = [
        Contact.tenant_id == tenant_id,
        Contact.erased_at.is_(None),
    ]
    tags = audience.get("tags") or []
    if tags:
        conditions.append(
            or_(
                *[
                    func.json_contains(Contact.tags, json.dumps(tag)) == 1
                    for tag in tags
                ]
            )
        )
    contact_ids = audience.get("contact_ids") or []
    if contact_ids:
        conditions.append(Contact.id.in_(contact_ids))
    return conditions


def _run_validation(
    session: Session,
    *,
    tenant_id: str,
    job: JobRun,
    campaign: Campaign,
    validation: CampaignValidation,
    generation: int,
) -> None:
    validation_started = monotonic()
    now = _now()
    conditions = _recipient_conditions(tenant_id, campaign.audience)
    candidate_query = select(Contact.id)
    if campaign.source_import_id is not None:
        candidate_query = candidate_query.join(
            ContactImportRow,
            ContactImportRow.contact_id == Contact.id,
        ).where(
            ContactImportRow.tenant_id == tenant_id,
            ContactImportRow.import_id == campaign.source_import_id,
            ContactImportRow.contact_id.is_not(None),
            ContactImportRow.selected.is_(True),
        )
    contact_ids = list(
        session.execute(
            candidate_query.where(*conditions)
            .distinct()
            .order_by(Contact.id)
            .limit(_AUDIENCE_LIMIT + 1)
        )
        .scalars()
        .all()
    )
    if len(contact_ids) > _AUDIENCE_LIMIT:
        raise ServiceError(
            "CAMPAIGN_AUDIENCE_LIMIT_EXCEEDED",
            "活动受众超过允许上限",
            status_code=422,
        )
    contacts = (
        list(
            session.execute(
                select(Contact)
                .where(Contact.tenant_id == tenant_id, Contact.id.in_(contact_ids))
                .order_by(Contact.id)
            )
            .scalars()
            .all()
        )
        if contact_ids
        else []
    )
    source_rows: dict[str, ContactImportRow] = {}
    if campaign.source_import_id is not None and contact_ids:
        ranked_rows = (
            select(
                ContactImportRow.id.label("id"),
                func.row_number()
                .over(
                    partition_by=ContactImportRow.contact_id,
                    order_by=(ContactImportRow.row_number, ContactImportRow.id),
                )
                .label("source_rank"),
            )
            .where(
                ContactImportRow.tenant_id == tenant_id,
                ContactImportRow.import_id == campaign.source_import_id,
                ContactImportRow.contact_id.in_(contact_ids),
                ContactImportRow.selected.is_(True),
            )
            .subquery()
        )
        first_source_ids = select(ranked_rows.c.id).where(
            ranked_rows.c.source_rank == 1
        )
        rows = list(
            session.execute(
                select(ContactImportRow)
                .where(ContactImportRow.id.in_(first_source_ids))
                .order_by(ContactImportRow.contact_id)
            )
            .scalars()
            .all()
        )
        for row in rows:
            if row.contact_id:
                source_rows.setdefault(row.contact_id, row)
    deduped: dict[str, Contact] = {contact.id: contact for contact in contacts}
    latest_consent: dict[str, str] = {}
    if contact_ids:
        ranked_consent = (
            select(
                ConsentEvent.contact_id,
                ConsentEvent.action,
                func.row_number()
                .over(
                    partition_by=ConsentEvent.contact_id,
                    order_by=(ConsentEvent.occurred_at.desc(), ConsentEvent.id.desc()),
                )
                .label("consent_rank"),
            )
            .where(
                ConsentEvent.tenant_id == tenant_id,
                ConsentEvent.contact_id.in_(contact_ids),
                ConsentEvent.channel == "whatsapp",
                ConsentEvent.purpose == "marketing",
                # AC11.01B-A：只认执行时点已生效的事件；未来 grant 不能洗白 withdraw。
                ConsentEvent.occurred_at <= now,
            )
            .subquery()
        )
        latest_consent = {
            contact_id: action
            for contact_id, action in session.execute(
                select(ranked_consent.c.contact_id, ranked_consent.c.action).where(
                    ranked_consent.c.consent_rank == 1
                )
            )
        }
    eligible = 0
    suppressed = 0
    errors: list[dict[str, Any]] = []
    # 每次 validation 都代表当前配置的完整事实集合；同一活动重新验证时
    # 在事务内替换旧物化行，不能撞唯一键或把旧受众与新结果混合。
    session.execute(
        delete(CampaignRecipient).where(
            CampaignRecipient.tenant_id == tenant_id,
            CampaignRecipient.campaign_id == campaign.id,
        )
    )
    slow_warned = False
    renewed_at = 0.0
    for contact in deduped.values():
        elapsed = monotonic() - validation_started
        if not slow_warned and elapsed > _LEASE_SECONDS / 2:
            slow_warned = True
            logger.warning(
                "campaign validation exceeded half lease",
                extra={
                    "event": "campaign_validation_slow",
                    "job_id": job.id,
                    "campaign_id": campaign.id,
                    "elapsed_seconds": round(elapsed, 3),
                },
            )
        if elapsed - renewed_at >= _LEASE_RENEW_SECONDS:
            renewed_at = elapsed
            # 瞬时 DB 失败返回 False：租约继续衰减，下一个 20s 再试。CAS 丢失会
            # 抛 `_LeaseLost` 直接中止——继续跑只会把假降级再带回来。
            _renew_lease(
                tenant_id=tenant_id,
                job_id=job.id,
                generation=generation,
                campaign_id=campaign.id,
            )
        source_row = source_rows.get(contact.id)
        # 同意事件是最终依据：latest_consent 只含 occurred_at<=now 的最新一条，
        # 未来 grant 不能让此前 withdraw 洗白。contacts.suppressed 仍作为独立的
        # 显式 suppression 闸（可能因未来事件提前为真/假），不用于判最新 withdraw。
        if contact.suppressed or latest_consent.get(contact.id) == "withdraw":
            suppressed += 1
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    campaign_id=campaign.id,
                    contact_id=contact.id,
                    step=1,
                    eligibility="suppressed",
                    reason_code="contact_suppressed",
                    variable_snapshot={},
                    source_row_id=source_row.id if source_row else None,
                    rendered_hash="0" * 64,
                )
            )
            continue
        if latest_consent.get(contact.id) != "grant":
            errors.append(
                {
                    "code": "CONSENT_MISSING",
                    "contact_id": contact.id,
                    "variables": [],
                }
            )
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    campaign_id=campaign.id,
                    contact_id=contact.id,
                    step=1,
                    eligibility="pending",
                    reason_code="consent_missing",
                    variable_snapshot={},
                    source_row_id=source_row.id if source_row else None,
                    rendered_hash="0" * 64,
                )
            )
            continue
        snapshot: dict[str, Any] = {}
        missing: list[str] = []
        for key, binding in campaign.variable_bindings.items():
            if not isinstance(binding, dict):
                missing.append(key)
                continue
            value = _value_for_contact(
                contact,
                source=binding.get("source", ""),
                source_row=source_row,
            )
            if value is None:
                fallback = binding.get("fallback")
                if isinstance(fallback, str) and fallback:
                    value = fallback
            if value is None:
                missing.append(key)
                continue
            snapshot[key] = value
        rendered_hash = hashlib.sha256(
            json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if missing:
            errors.append(
                {
                    "code": "VARIABLE_MISSING",
                    "contact_id": contact.id,
                    "variables": missing,
                }
            )
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    campaign_id=campaign.id,
                    contact_id=contact.id,
                    step=1,
                    eligibility="pending",
                    reason_code="variable_missing",
                    variable_snapshot=snapshot,
                    source_row_id=source_row.id if source_row else None,
                    rendered_hash=rendered_hash,
                )
            )
            continue
        eligible += 1
        session.add(
            CampaignRecipient(
                tenant_id=tenant_id,
                campaign_id=campaign.id,
                contact_id=contact.id,
                step=1,
                eligibility="eligible",
                reason_code=None,
                variable_snapshot=snapshot,
                source_row_id=source_row.id if source_row else None,
                rendered_hash=rendered_hash,
            )
        )
    validation.eligible_count = eligible
    validation.suppressed_count = suppressed
    validation.errors = errors
    validation.validation_token_hash = hashlib.sha256(
        validation_token(
            validation_id=validation.id,
            campaign_id=campaign.id,
            campaign_version=campaign.version,
            config_hash=campaign.config_hash,
            expires_at=validation.expires_at,
        ).encode()
    ).hexdigest()
    # 终态写条件化：GET_LOCK 失效（wait_timeout 静默掉锁、部署重叠）时旧持有者
    # 可能已经不是作业所有者；盲写会把赢家的有效结果覆盖成 failed 指向（终态污染）。
    finished = session.execute(
        update(JobRun)
        .where(
            JobRun.tenant_id == tenant_id,
            JobRun.id == job.id,
            JobRun.lease_generation == generation,
            JobRun.status == "running",
        )
        .values(
            status="succeeded",
            lease_until=None,
            processed=eligible + suppressed + len(errors),
            succeeded=eligible,
            # Business validation issues are result facts, not an infrastructure failure.
            failed=0,
            result_resource_type="campaign_validation",
            result_resource_id=validation.id,
        )
        .execution_options(synchronize_session=False)
    )
    if rowcount(finished) != 1:
        raise _LeaseLost("terminal")
    # campaign 行自本事务开始就被 FOR UPDATE 持有，写它不会与赢家交错。
    campaign.status = "draft"
    campaign.validation_hash = campaign.config_hash
    campaign.validation_expires_at = validation.expires_at


def _process_claimed_validation(
    claimed: tuple[str, str, str, int, int],
) -> bool:
    tenant_id, job_id, campaign_id, expected_version, generation = claimed
    try:
        with db.session() as session:
            # 长事务不锁 job 行：受众循环里要按 ~20s 用独立连接续租，行锁会让
            # 那次 UPDATE 阻塞到 innodb_lock_wait_timeout，续租永远落不了地。
            # 归属用领取时递增的 lease_generation 做 CAS；单实例（GET_LOCK）下
            # 本次处理期间不会有别的进程改 generation。
            job = session.execute(
                select(JobRun).where(
                    JobRun.tenant_id == tenant_id, JobRun.id == job_id
                )
            ).scalar_one()
            if job.lease_generation != generation or job.status != "running":
                return False
            validation = session.execute(
                select(CampaignValidation).where(
                    CampaignValidation.tenant_id == tenant_id,
                    CampaignValidation.job_id == job_id,
                )
            ).scalar_one()
            campaign = session.execute(
                select(Campaign)
                .where(
                    Campaign.tenant_id == tenant_id,
                    Campaign.id == campaign_id,
                )
                .with_for_update()
            ).scalar_one()
            initiator = session.execute(
                select(Membership).where(
                    Membership.tenant_id == tenant_id,
                    Membership.id == job.initiator_id,
                )
            ).scalar_one_or_none()
            if initiator is None or initiator.status != "active":
                raise ValueError("initiator unavailable")
            user = session.get(User, initiator.user_id)
            if user is None or user.disabled:
                raise ValueError("initiator disabled")
            if "campaigns.edit" not in permissions(
                session, tenant_id, job.initiator_id
            ):
                raise PermissionError("initiator permission revoked")
            # F11.02：领取后、派发前复验活动状态——暂停/取消的活动必须就地终止，
            # 不能因为作业已入队就继续物化结果。终态活动不回写 draft。
            if campaign.status in _INACTIVE_STATUSES:
                raise ValueError("campaign paused or cancelled")
            if (
                campaign.status != "validating"
                or campaign.version != expected_version
                or campaign.config_hash != validation.config_hash
            ):
                raise ValueError("campaign changed")
            _run_validation(
                session,
                tenant_id=tenant_id,
                job=job,
                campaign=campaign,
                validation=validation,
                generation=generation,
            )
            session.commit()
    except _LeaseLost as lost:
        # 丢了单：回滚本次物化行，不写任何终态，让赢家独占该作业行。
        logger.warning(
            "campaign validation lost its job lease",
            extra={
                "event": "worker_lease_lost",
                "job_id": job_id,
                "campaign_id": campaign_id,
                "lease_generation": generation,
                "lease_stage": lost.stage,
            },
        )
        return False
    except Exception as exc:
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
                .with_for_update()
            ).scalar_one()
            if job.lease_generation != generation or job.status != "running":
                # 已经不是我们的作业：旧持有者闭嘴，不写别人的终态。
                return False
            campaign = session.execute(
                select(Campaign)
                .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
                .with_for_update()
            ).scalar_one()
            job.status = "failed"
            if isinstance(exc, PermissionError):
                job.error_code = "INITIATOR_PERMISSION_REVOKED"
            elif isinstance(exc, ServiceError):
                job.error_code = exc.code
            else:
                job.error_code = "CAMPAIGN_VALIDATION_FAILED"
            job.lease_until = None
            # 只在活动仍处于 validating 时回退；paused/cancelled 保持原状，
            # 否则一次失败的领取会把已取消的活动复活成 draft。
            if campaign.status == "validating":
                campaign.status = "draft"
            session.commit()
    return True


def process_next_campaign_validation() -> bool:
    while True:
        claimed = _claim_next_validation()
        if claimed is None:
            return False
        if _process_claimed_validation(claimed):
            return True
