"""F11.01-B 营销派发：把 eligible 收件人物化成 queued 模板 Message。

执行语义见 docs/api/API-CONTRACT.md 的 F11.01-B 段与 STATES SM06：
- 批次 ≤200，批次开始锁 campaign 行并校验 running/租约/expected_version/取消请求；
- `campaign_recipients.message_id` 只由 `WHERE message_id IS NULL` 的 CAS 写一次；
- `client_message_id` 由 tenant+campaign+contact+step 确定性生成，重领复用同一条 Message；
- 守卫失败不失败活动：活动 paused、Job retrying、记 `CAMPAIGN_*`；连续 5 次批次异常才 failed。
"""

from __future__ import annotations

import hashlib
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.message_secrets import (
    encrypt_recipient_snapshot,
    encrypt_template_snapshot,
)
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    QuotaBucket,
)
from app.modules.conversations.outbound import (
    POLICY_VERSION,
    _canonical_variables,
    _send_v1_declaration,
)
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.message_templates.models import MessageTemplate

logger = logging.getLogger("app.modules.campaigns.dispatch")

KIND = "campaign_dispatch"
BATCH_SIZE = 200
_LEASE_SECONDS = 60
_MAX_BATCH_FAILURES = 5
# 批次执行中按 ~1/3 租约续期，避免长批次被误判为 worker 已死。
_RENEW_SECONDS = 20
_CLIENT_IDS = UUID("6f1d0f8e-1f5a-4f0e-9b7a-0d6f1f0f6a11")

# 守卫失败：活动 paused + Job retrying，不失败活动。
_GUARD_CODES = {
    "tenant": "CAMPAIGN_TENANT_INACTIVE",
    "connection": "CAMPAIGN_CONNECTION_INACTIVE",
    "template": "CAMPAIGN_TEMPLATE_UNAVAILABLE",
    "permission": "CAMPAIGN_SEND_PERMISSION_REVOKED",
    "quota": "CAMPAIGN_QUOTA_NOT_CONFIGURED",
}


class DispatchGuardError(Exception):
    """批次开始前的守卫失败：活动暂停而不是失败。"""

    def __init__(self, guard: str) -> None:
        super().__init__(guard)
        self.guard = guard


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def snapshot_context(kind: str, message_id: str) -> str:
    """快照加解密 context 的唯一生成处；出网侧按 message.id 解密，本处必须同源。"""

    return f"message-{kind}:{message_id}"


def client_message_id_for(tenant_id: str, campaign_id: str, contact_id: str, step: int) -> str:
    """tenant+campaign+contact+step 确定性 UUID：重领同键复用同一 Message。"""

    return str(uuid5(_CLIENT_IDS, f"{tenant_id}:{campaign_id}:{contact_id}:{step}"))


def claim_next_dispatch() -> tuple[str, str, str, int, int] | None:
    """领取一个可执行的 campaign_dispatch Job。"""

    with db.session() as session:
        current = _now()
        job = session.execute(
            select(JobRun)
            .join(Campaign, Campaign.id == JobRun.resource_id)
            .where(
                JobRun.kind == KIND,
                JobRun.resource_type == "campaign",
                Campaign.tenant_id == JobRun.tenant_id,
                Campaign.status.in_(("scheduled", "running")),
                (
                    (
                        JobRun.status.in_(("pending", "retrying"))
                        & (JobRun.next_retry_at.is_not(None))
                        & (JobRun.next_retry_at <= current)
                    )
                    | (
                        (JobRun.status == "running")
                        & (
                            JobRun.lease_until.is_(None)
                            | (JobRun.lease_until <= current)
                        )
                    )
                ),
                JobRun.cancel_requested_at.is_(None),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .with_for_update(skip_locked=True)
            .limit(1)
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


def _renew_lease(tenant_id: str, job_id: str, generation: int) -> None:
    """独立连接续租：主事务持有 campaign 行锁，续租不能被它挡住。"""

    try:
        with db.session() as session:
            session.execute(
                update(JobRun)
                .where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.id == job_id,
                    JobRun.lease_generation == generation,
                    JobRun.status == "running",
                )
                .values(lease_until=_now() + timedelta(seconds=_LEASE_SECONDS))
            )
            session.commit()
    except Exception:  # 续租失败不中断批次；租约到期由下一个 worker 接管
        logger.warning(
            "campaign dispatch lease renew failed",
            extra={"event": "campaign_dispatch_renew_failed", "job_id": job_id},
        )


def _batch_failure(session: Session, *, job: JobRun, campaign: Campaign, exc: Exception) -> None:
    """批次异常：<5 次 retrying（指数退避），第 5 次 Job failed + 活动 failed。"""

    job.lease_until = None
    if job.attempt >= _MAX_BATCH_FAILURES:
        job.status = "failed"
        job.error_code = "CAMPAIGN_DISPATCH_FAILED"
        campaign.status = "failed"
        campaign.version += 1
        job.expected_resource_version = campaign.version
        logger.error(
            "campaign dispatch failed",
            extra={"event": "campaign_dispatch_failed", "job_id": job.id, "error": str(exc)},
        )
        return
    delay = min(2 ** max(job.attempt, 1), 60)
    job.status = "retrying"
    job.next_retry_at = _now() + timedelta(seconds=delay)
    if isinstance(exc, DispatchGuardError):
        code = _GUARD_CODES[exc.guard]
        campaign.status = "paused"
        campaign.version += 1
        job.expected_resource_version = campaign.version
        job.error_code = code
        logger.warning(
            "campaign dispatch guard failed",
            extra={"event": "campaign_dispatch_guard", "job_id": job.id, "reason": code},
        )
    else:
        job.error_code = "CAMPAIGN_DISPATCH_RETRY"


def _guard(session: Session, campaign: Campaign, template: MessageTemplate) -> None:
    tenant = session.get(Tenant, campaign.tenant_id)
    if tenant is None or tenant.status != "active":
        raise DispatchGuardError("tenant")
    connection = session.execute(
        select(BusinessConnection).where(
            BusinessConnection.tenant_id == campaign.tenant_id,
            BusinessConnection.id == campaign.connection_id,
        )
    ).scalar_one_or_none()
    if connection is None or connection.status != "active":
        raise DispatchGuardError("connection")
    if template.approval != "approved":
        raise DispatchGuardError("template")
    try:
        _send_v1_declaration(template)
    except Exception:
        raise DispatchGuardError("template") from None
    authorized_by = campaign.authorized_by
    if authorized_by is None:
        raise DispatchGuardError("permission")
    membership = session.get(Membership, (campaign.tenant_id, authorized_by))
    if (
        membership is None
        or membership.status != "active"
        or "messages.send" not in permissions(session, campaign.tenant_id, authorized_by)
    ):
        raise DispatchGuardError("permission")
    # 模板营销不建预留：只校验 messages 周期桶可用（已配置上限或已有桶）。
    bucket = session.execute(
        select(QuotaBucket.id)
        .where(QuotaBucket.tenant_id == campaign.tenant_id, QuotaBucket.metric == "messages")
        .limit(1)
    ).scalar_one_or_none()
    if bucket is None:
        raise DispatchGuardError("quota")


def _conversation_for(
    session: Session, campaign: Campaign, contact_id: str, member_id: str
) -> Conversation:
    existing = session.execute(
        select(Conversation)
        .where(
            Conversation.tenant_id == campaign.tenant_id,
            Conversation.connection_id == campaign.connection_id,
            Conversation.contact_id == contact_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    row = Conversation(
        tenant_id=campaign.tenant_id,
        connection_id=campaign.connection_id,
        contact_id=contact_id,
        external_chat_id=None,
        last_message_seq=0,
        archived=False,
        starred=False,
    )
    session.add(row)
    session.flush()
    _ = member_id
    return row


def _materialize_batch(
    session: Session,
    *,
    campaign: Campaign,
    template: MessageTemplate,
    settings: Settings,
    renew: Any = None,
) -> tuple[int, int]:
    """物化一批 eligible 收件人；返回 (成功条数, 剩余未派发条数)。"""

    rows = list(
        session.execute(
            select(CampaignRecipient)
            .where(
                CampaignRecipient.tenant_id == campaign.tenant_id,
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.eligibility == "eligible",
                CampaignRecipient.message_id.is_(None),
            )
            .order_by(CampaignRecipient.created_at, CampaignRecipient.id)
            .with_for_update(skip_locked=True)
            .limit(BATCH_SIZE)
        ).scalars()
    )
    member_id = campaign.authorized_by or campaign.created_by
    declaration = _send_v1_declaration(template)
    created = 0
    now = _now()
    last_renew = time.monotonic()
    for recipient in rows:
        elapsed = time.monotonic() - last_renew
        if elapsed >= _RENEW_SECONDS:
            last_renew = time.monotonic()
            if renew is not None:
                renew()
        contact = session.get(Contact, (campaign.tenant_id, recipient.contact_id))
        if contact is None:
            continue
        recipient_addr = contact.phone_e164 or ""
        variables = {
            str(k): str(v) for k, v in (recipient.variable_snapshot or {}).items()
        }
        variables_hash = hashlib.sha256(
            _canonical_variables(variables).encode()
        ).hexdigest()
        intent_hash = hashlib.sha256(
            "|".join(
                [
                    campaign.tenant_id,
                    campaign.id,
                    contact.id,
                    str(recipient.step),
                    template.id,
                    str(template.template_version),
                    variables_hash,
                ]
            ).encode()
        ).hexdigest()
        client_message_id = client_message_id_for(
            campaign.tenant_id, campaign.id, contact.id, recipient.step
        )
        existing = session.execute(
            select(Message).where(
                Message.tenant_id == campaign.tenant_id,
                Message.client_message_id == client_message_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            conversation = _conversation_for(session, campaign, contact.id, member_id)
            conversation.last_message_seq += 1
            conversation.last_message_at = now
            message_id = str(uuid5(_CLIENT_IDS, f"message:{client_message_id}"))
            message = Message(
                tenant_id=campaign.tenant_id,
                id=message_id,
                conversation_id=conversation.id,
                connection_id=campaign.connection_id,
                seq=conversation.last_message_seq,
                direction="outbound",
                kind="template",
                body=None,
                purpose="marketing",
                message_template_id=template.id,
                template_version=template.template_version,
                locale=template.locale,
                variables_json=encrypt_template_snapshot(
                    {
                        "variables": variables,
                        "template": {
                            "external_id": template.external_id,
                            "name": template.name,
                            "locale": template.locale,
                            "template_version": template.template_version,
                            "category": declaration["category"],
                            "parameters": declaration["parameters"],
                        },
                    },
                    context=snapshot_context("template", message_id),
                    settings=settings,
                ),
                variables_hash=variables_hash,
                status="queued",
                client_message_id=client_message_id,
                initiator_type="member",
                initiator_id=member_id,
                business_basis_type="campaign_dispatch",
                business_basis_id=campaign.id,
                policy_version=POLICY_VERSION,
                recipient_snapshot_ciphertext=encrypt_recipient_snapshot(
                    recipient_addr,
                    context=snapshot_context("recipient", message_id),
                    settings=settings,
                ),
                intent_hash=intent_hash,
                dispatch_generation=0,
                occurred_at=now,
            )
            session.add(message)
            session.flush()
            message_id = message.id
        else:
            message_id = existing.id
        # 只有派发能写 message_id，且只写一次。
        result = session.execute(
            update(CampaignRecipient)
            .where(
                CampaignRecipient.tenant_id == campaign.tenant_id,
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.id == recipient.id,
                CampaignRecipient.message_id.is_(None),
            )
            .values(message_id=message_id, updated_at=now, version=CampaignRecipient.version + 1)
        )
        if getattr(result, "rowcount", 0) == 1:
            created += 1
    remaining = session.execute(
        select(CampaignRecipient.id)
        .where(
            CampaignRecipient.tenant_id == campaign.tenant_id,
            CampaignRecipient.campaign_id == campaign.id,
            CampaignRecipient.eligibility == "eligible",
            CampaignRecipient.message_id.is_(None),
        )
        .limit(1)
    ).scalar_one_or_none()
    return created, 0 if remaining is None else 1


def process_claimed_dispatch(
    claimed: tuple[str, str, str, int, int], settings: Settings
) -> bool:
    tenant_id, job_id, campaign_id, expected_version, generation = claimed
    try:
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
                .with_for_update()
            ).scalar_one_or_none()
            if job is None or job.lease_generation != generation or job.status != "running":
                return False
            campaign = session.execute(
                select(Campaign)
                .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
                .with_for_update()
            ).scalar_one_or_none()
            if campaign is None:
                job.status = "failed"
                job.error_code = "CAMPAIGN_NOT_FOUND"
                job.lease_until = None
                session.commit()
                return True
            if job.cancel_requested_at is not None or campaign.status == "cancelled":
                job.status = "cancelled"
                job.lease_until = None
                session.commit()
                return True
            if campaign.status not in {"scheduled", "running"}:
                job.lease_until = None
                session.commit()
                return False
            if (
                campaign.version != expected_version
                or campaign.version != job.expected_resource_version
            ):
                job.error_code = "CAMPAIGN_VERSION_CHANGED"
                job.lease_until = None
                session.commit()
                return False
            template = session.get(MessageTemplate, (tenant_id, campaign.message_template_id))
            try:
                if template is None:
                    raise DispatchGuardError("template")
                _guard(session, campaign, template)
            except DispatchGuardError as exc:
                _batch_failure(session, job=job, campaign=campaign, exc=exc)
                session.commit()
                return True
            if campaign.status == "scheduled":
                campaign.status = "running"
                session.flush()
            created, remaining = _materialize_batch(
                session,
                campaign=campaign,
                template=template,
                settings=settings,
                renew=lambda: _renew_lease(tenant_id, job_id, generation),
            )
            job.lease_until = _now() + timedelta(seconds=_LEASE_SECONDS)
            job.next_retry_at = _now()
            if remaining == 0:
                job.status = "succeeded"
                job.lease_until = None
                job.error_code = None
            else:
                job.status = "retrying"
            session.commit()
            logger.info(
                "campaign dispatch batch",
                extra={
                    "event": "campaign_dispatch_batch",
                    "campaign_id": campaign_id,
                    "job_id": job_id,
                    "batch_created": created,
                    "batch_remaining": remaining,
                },
            )
            return True
    except Exception as exc:  # 批次异常：指数退避，5 次才失败
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
                .with_for_update()
            ).scalar_one_or_none()
            campaign = session.execute(
                select(Campaign)
                .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
                .with_for_update()
            ).scalar_one_or_none()
            if job is None or campaign is None:
                return False
            if job.lease_generation != generation:
                return False
            _batch_failure(session, job=job, campaign=campaign, exc=exc)
            session.commit()
        return True


def process_next_dispatch(settings: Settings) -> bool:
    while True:
        claimed = claim_next_dispatch()
        if claimed is None:
            return False
        if process_claimed_dispatch(claimed, settings):
            return True


def dispatch_status_hint(session: Session) -> dict[str, Any]:
    """只读统计，供 worker --status 与排障使用。"""

    pending = session.execute(
        select(JobRun.id)
        .where(JobRun.kind == KIND, JobRun.status.in_(("pending", "retrying", "running")))
        .limit(100)
    ).scalars().all()
    return {"dispatch_jobs": len(pending)}
