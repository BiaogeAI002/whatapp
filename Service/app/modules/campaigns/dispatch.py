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
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.campaigns import media as campaign_media
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.connections.models import BusinessConnection
from app.modules.contacts.service import campaign_basis_decision
from app.modules.conversations.message_secrets import (
    encrypt_recipient_snapshot,
    encrypt_template_snapshot,
    snapshot_context,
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
from app.modules.quotas.service import period_start as quota_period_start

logger = logging.getLogger("app.modules.campaigns.dispatch")

KIND = "campaign_dispatch"
BATCH_SIZE = 200
_LEASE_SECONDS = 60
_MAX_BATCH_FAILURES = 5
# 批次执行中按 ~1/3 租约续期，避免长批次被误判为 worker 已死。
_RENEW_SECONDS = 20
# 物化完但消息还没终结时的下一次收口检查间隔（SM06：默认 ≤60s）。
# 每次检查都会重跑 _guard，多活动并发时 5s 太密，取 20s；仍在冻结上限内。
_COMPLETION_POLL_SECONDS = 20
# 只有这些消息状态算「未终结」，全部离开才允许 running -> completed。
_UNFINISHED_MESSAGE_STATUSES = ("queued", "submitting", "retry_wait")
# 没有 phone_e164 的收件人不能加密空串；用固定标记占位，出网侧在解密前即判死。
_MISSING_RECIPIENT = "\x00missing-recipient"
_CLIENT_IDS = UUID("6f1d0f8e-1f5a-4f0e-9b7a-0d6f1f0f6a11")

# 守卫失败：活动 paused + Job retrying，不失败活动。
_GUARD_CODES = {
    "tenant": "CAMPAIGN_TENANT_INACTIVE",
    "connection": "CAMPAIGN_CONNECTION_INACTIVE",
    "template": "CAMPAIGN_TEMPLATE_UNAVAILABLE",
    "permission": "CAMPAIGN_SEND_PERMISSION_REVOKED",
    "quota": "CAMPAIGN_QUOTA_NOT_CONFIGURED",
    # F11.01-C：媒体活动的两类 fail-closed 守卫（活动 paused，不判 failed）。
    "media_capability": "CAMPAIGN_MEDIA_UNSUPPORTED",
    "media_file": "CAMPAIGN_MEDIA_UNAVAILABLE",
}

_CAPTION_PLACEHOLDER = re.compile(r"\{\{([a-z][a-z0-9_]{0,31})\}\}")


def _render_caption(body: str, variables: dict[str, str]) -> str:
    """按预设正文用该收件人的变量快照渲染 caption（占位符规则与预设一致）。"""

    return _CAPTION_PLACEHOLDER.sub(
        lambda match: variables.get(match.group(1), ""), body
    )


class DispatchGuardError(Exception):
    """批次开始前的守卫失败：活动暂停而不是失败。"""

    def __init__(self, guard: str) -> None:
        super().__init__(guard)
        self.guard = guard


class DispatchLeaseLost(Exception):
    """续租失败：本 worker 已丢失 generation，必须立刻让本批失败。"""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def client_message_id_for(tenant_id: str, campaign_id: str, contact_id: str, step: int) -> str:
    """tenant+campaign+contact+step 确定性 UUID：重领同键复用同一 Message。"""

    return str(uuid5(_CLIENT_IDS, f"{tenant_id}:{campaign_id}:{contact_id}:{step}"))


# 1213 deadlock / 1205 lock wait timeout：拿锁冲突时本轮空过，交给主循环退避。
_LOCK_CONTENTION_CODES = frozenset({1205, 1213})


def _is_lock_contention(exc: Exception) -> bool:
    code = getattr(getattr(exc, "orig", None), "args", None)
    if not isinstance(code, tuple) or not code:
        return False
    return code[0] in _LOCK_CONTENTION_CODES


def claim_next_dispatch() -> tuple[str, str, str, int, int] | None:
    """领取一个可执行的 campaign_dispatch Job。

    只查 `job_runs` 单表并 SKIP LOCKED：领取事务只持 job 行锁、立即提交，
    活动状态判定全部留给 `process_claimed_dispatch`（它先锁 campaign 再读 job），
    与 pause/resume/cancel 的 campaign -> job 顺序一致，不产生 ABBA。
    注意：不要在这里 join campaigns——SQLAlchemy 2.0.54 的 MySQL dialect 不支持
    `FOR UPDATE OF`（supports_for_update_of 为 False），`with_for_update` 的 of
    参数会被静默丢弃，join 上的 FOR UPDATE 会把 campaigns 行一起锁住，锁序又
    变回 job -> campaign。
    """

    current = _now()
    try:
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(
                    JobRun.kind == KIND,
                    JobRun.resource_type == "campaign",
                    (
                        (
                            JobRun.status.in_(("pending", "retrying"))
                            & JobRun.next_retry_at.is_not(None)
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
    except OperationalError as exc:
        if _is_lock_contention(exc):
            logger.warning(
                "campaign dispatch claim hit lock contention",
                extra={"event": "campaign_dispatch_claim_contention"},
            )
            return None
        raise


def _renew_lease(tenant_id: str, job_id: str, generation: int) -> None:
    """独立连接续租；主事务不再持 Job 行锁，所以这里不会自锁。

    续租失败必须让本批失败（抛 DispatchLeaseLost）：只 warn 会让一个已经
    丢掉 generation 的 worker 继续物化，随后整批写入被 CAS 丢弃。
    """

    with db.session() as session:
        result = session.execute(
            update(JobRun)
            .where(
                JobRun.tenant_id == tenant_id,
                JobRun.id == job_id,
                JobRun.lease_generation == generation,
                JobRun.status == "running",
            )
            .values(lease_until=_now() + timedelta(seconds=_LEASE_SECONDS))
        )
        if getattr(result, "rowcount", 0) != 1:
            session.rollback()
            raise DispatchLeaseLost("campaign dispatch lease lost during renewal")
        session.commit()


def _cas_update_job(
    session: Session, *, tenant_id: str, job_id: str, generation: int, **values: Any
) -> bool:
    """按 lease_generation CAS 写 Job；丢代的 worker 既不能写 Job 也不能写活动。"""

    result = session.execute(
        update(JobRun)
        .where(
            JobRun.tenant_id == tenant_id,
            JobRun.id == job_id,
            JobRun.lease_generation == generation,
            JobRun.status == "running",
        )
        .values(**values)
    )
    return getattr(result, "rowcount", 0) == 1


def _batch_failure(
    session: Session,
    *,
    tenant_id: str,
    job_id: str,
    generation: int,
    attempt: int,
    campaign: Campaign,
    exc: Exception,
) -> bool:
    """批次异常收口；返回 Job 的 CAS 是否命中。

    连续失败计数落在 `job_runs.attempt` 上（该 Job 的 `JobView` 不暴露 attempt）：
    领取时 +1，成功批次清零，守卫失败回退本次 +1，因此结算时 attempt 就等于
    「自上一次成功批次以来的连续失败批次」。契约冻结的是「连续 5 次批次故障
    才失败」，不是累计领取次数。
    """

    if isinstance(exc, DispatchGuardError):
        # 守卫失败不失败活动：paused + retrying + CAMPAIGN_*，且不计入连续失败。
        streak = max(attempt - 1, 0)
        new_version = campaign.version + 1
        applied = _cas_update_job(
            session,
            tenant_id=tenant_id,
            job_id=job_id,
            generation=generation,
            status="retrying",
            error_code=_GUARD_CODES[exc.guard],
            lease_until=None,
            next_retry_at=None,
            attempt=streak,
            expected_resource_version=new_version,
        )
        if not applied:
            return False
        campaign.status = "paused"
        campaign.version = new_version
        logger.warning(
            "campaign dispatch guard failed",
            extra={
                "event": "campaign_dispatch_guard",
                "job_id": job_id,
                "reason": _GUARD_CODES[exc.guard],
                "consecutive_failures": streak,
            },
        )
        return True

    streak = attempt
    if streak >= _MAX_BATCH_FAILURES:
        new_version = campaign.version + 1
        applied = _cas_update_job(
            session,
            tenant_id=tenant_id,
            job_id=job_id,
            generation=generation,
            status="failed",
            error_code="CAMPAIGN_DISPATCH_FAILED",
            lease_until=None,
            next_retry_at=None,
            attempt=streak,
            expected_resource_version=new_version,
        )
        if not applied:
            return False
        campaign.status = "failed"
        campaign.version = new_version
        logger.error(
            "campaign dispatch failed",
            extra={
                "event": "campaign_dispatch_failed",
                "job_id": job_id,
                "error": str(exc),
                "consecutive_failures": streak,
            },
        )
        return True

    delay = min(2 ** max(streak, 1), 60)
    return _cas_update_job(
        session,
        tenant_id=tenant_id,
        job_id=job_id,
        generation=generation,
        status="retrying",
        error_code="CAMPAIGN_DISPATCH_RETRY",
        lease_until=None,
        next_retry_at=_now() + timedelta(seconds=delay),
        attempt=streak,
    )


def _guard(
    session: Session,
    campaign: Campaign,
    template: MessageTemplate,
    settings: Settings,
) -> None:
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
    # 模板漂移：活动创建时冻结的模板体必须仍是当前模板体，外部 ID 也必须还在。
    if not template_matches_campaign(template, campaign):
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
        .where(
            QuotaBucket.tenant_id == campaign.tenant_id,
            QuotaBucket.metric == "messages",
            QuotaBucket.period_start == quota_period_start(_now()),
        )
        .limit(1)
    ).scalar_one_or_none()
    if bucket is None:
        raise DispatchGuardError("quota")
    # F11.01-C：媒体活动再校验连接能力与文件可用性；失败本批零物化。
    media_file_id = campaign_media.campaign_media_file_id(campaign)
    if media_file_id is not None:
        if (
            campaign_media.connection_send_media(
                session,
                tenant_id=campaign.tenant_id,
                connection_id=campaign.connection_id,
            )
            != "supported"
        ):
            raise DispatchGuardError("media_capability")
        if (
            campaign_media.media_file_problem(
                session,
                tenant_id=campaign.tenant_id,
                file_id=media_file_id,
                settings=settings,
            )
            is not None
        ):
            raise DispatchGuardError("media_file")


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
    # F11.01-C：快照带媒体时物化 kind="media"，否则维持既有模板路径。
    content = campaign.content if isinstance(campaign.content, dict) else {}
    preset = content.get("content_preset")
    media_file_id = campaign_media.campaign_media_file_id(campaign)
    caption_template = (
        str(preset.get("body") or "") if media_file_id and isinstance(preset, dict) else None
    )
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
        basis = campaign_basis_decision(
            session,
            tenant_id=campaign.tenant_id,
            contact=contact,
            contact_id=recipient.contact_id,
            at=now,
        )
        if basis.reason_code is not None:
            # F11.02-B：跳过即终态。同事务把 eligible 单向降级为 suppressed，
            # message_id 保持 NULL；不建 Message、不写 policy check、不占额度。
            result = session.execute(
                update(CampaignRecipient)
                .where(
                    CampaignRecipient.tenant_id == campaign.tenant_id,
                    CampaignRecipient.campaign_id == campaign.id,
                    CampaignRecipient.id == recipient.id,
                    CampaignRecipient.eligibility == "eligible",
                    CampaignRecipient.message_id.is_(None),
                )
                .values(
                    eligibility="suppressed",
                    reason_code=basis.reason_code,
                    updated_at=now,
                    version=CampaignRecipient.version + 1,
                )
            )
            if getattr(result, "rowcount", 0) != 1:
                logger.warning(
                    "campaign recipient suppression CAS lost",
                    extra={
                        "event": "campaign_recipient_suppression_cas_lost",
                        "campaign_id": campaign.id,
                        "recipient_id": recipient.id,
                    },
                )
            continue
        assert contact is not None
        recipient_addr = (contact.phone_e164 or "").strip()
        # 空地址不能加密空串（AEAD 拒绝空明文）；占位标记不会被发送：
        # 出网侧对 campaign basis 要求 phone_e164，缺失时先判 recipient_missing。
        snapshot_recipient = recipient_addr or _MISSING_RECIPIENT
        variables = {
            str(k): str(v) for k, v in (recipient.variable_snapshot or {}).items()
        }
        variables_hash = hashlib.sha256(
            _canonical_variables(variables).encode()
        ).hexdigest()
        if media_file_id is not None:
            caption = _render_caption(caption_template or "", variables)
            intent_hash = hashlib.sha256(
                "|".join(
                    [
                        campaign.tenant_id,
                        campaign.id,
                        contact.id,
                        str(recipient.step),
                        "media",
                        media_file_id,
                        hashlib.sha256(caption.encode()).hexdigest(),
                    ]
                ).encode()
            ).hexdigest()
        else:
            caption = None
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
            message_kwargs: dict[str, Any] = {
                "tenant_id": campaign.tenant_id,
                "id": message_id,
                "conversation_id": conversation.id,
                "connection_id": campaign.connection_id,
                "seq": conversation.last_message_seq,
                "direction": "outbound",
                "body": None,
                "purpose": "marketing",
                "status": "queued",
                "client_message_id": client_message_id,
                "initiator_type": "member",
                "initiator_id": member_id,
                "business_basis_type": "campaign_dispatch",
                "business_basis_id": campaign.id,
                "policy_version": POLICY_VERSION,
                "recipient_snapshot_ciphertext": encrypt_recipient_snapshot(
                    snapshot_recipient,
                    context=snapshot_context("recipient", message_id),
                    settings=settings,
                ),
                "intent_hash": intent_hash,
                "dispatch_generation": 0,
                "occurred_at": now,
            }
            if media_file_id is not None:
                # 模板字段一律 null：媒体消息不发送模板正文，caption 用预设正文渲染。
                message = Message(
                    **message_kwargs,
                    kind="media",
                    caption=caption,
                    file_id=media_file_id,
                )
            else:
                message = Message(
                    **message_kwargs,
                    kind="template",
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


def campaign_template_snapshot(campaign: Campaign) -> Any:
    """活动创建时冻结的模板体；带内容预设时嵌在 content.message_template。"""

    content = campaign.content or {}
    if isinstance(content, dict) and "message_template" in content:
        return content["message_template"]
    return content


def template_matches_campaign(template: MessageTemplate, campaign: Campaign) -> bool:
    """模板漂移判定：外部 ID 非空，且模板体与活动快照完全一致。"""

    return bool(template.external_id) and template.body_schema == campaign_template_snapshot(
        campaign
    )


def _has_unfinished_messages(session: Session, tenant_id: str, campaign_id: str) -> bool:
    """还有 queued/submitting/retry_wait 的 campaign 消息时不能收口。"""

    return (
        session.execute(
            select(Message.id)
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == campaign_id,
                Message.status.in_(_UNFINISHED_MESSAGE_STATUSES),
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def process_claimed_dispatch(
    claimed: tuple[str, str, str, int, int], settings: Settings
) -> bool:
    tenant_id, job_id, campaign_id, expected_version, generation = claimed
    try:
        with db.session() as session:
            # 加锁顺序固定为 Campaign -> Job，且 Job 行不持锁（只用 generation CAS），
            # 与 pause/resume/cancel 的同一顺序一致，避免 ABBA。
            campaign = session.execute(
                select(Campaign)
                .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
                .with_for_update()
            ).scalar_one_or_none()
            if campaign is None:
                _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="failed",
                    error_code="CAMPAIGN_NOT_FOUND",
                    lease_until=None,
                    next_retry_at=None,
                )
                session.commit()
                return True
            job = session.execute(
                select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            ).scalar_one_or_none()
            if job is None or job.lease_generation != generation or job.status != "running":
                return False
            if job.cancel_requested_at is not None or campaign.status == "cancelled":
                _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="cancelled",
                    lease_until=None,
                    next_retry_at=None,
                )
                session.commit()
                return True
            if campaign.status == "paused":
                _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="retrying",
                    error_code="CAMPAIGN_PAUSED",
                    lease_until=None,
                    next_retry_at=None,
                )
                session.commit()
                return True
            if campaign.status not in {"scheduled", "running"}:
                _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="retrying",
                    lease_until=None,
                    next_retry_at=None,
                )
                session.commit()
                return True
            if (
                campaign.version != expected_version
                or campaign.version != job.expected_resource_version
            ):
                _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="retrying",
                    error_code="CAMPAIGN_VERSION_CHANGED",
                    lease_until=None,
                    next_retry_at=_now() + timedelta(seconds=1),
                )
                session.commit()
                return True
            template = session.get(MessageTemplate, (tenant_id, campaign.message_template_id))
            try:
                if template is None:
                    raise DispatchGuardError("template")
                _guard(session, campaign, template, settings)
            except DispatchGuardError as exc:
                applied = _batch_failure(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    attempt=job.attempt,
                    campaign=campaign,
                    exc=exc,
                )
                if not applied:
                    session.rollback()
                    return False
                session.commit()
                return True
            if campaign.status == "scheduled":
                # 改活动状态的收口必须 version+1 并在同一事务同步 expected version，
                # 否则 ETag 失效、后续 pause/resume 的 If-Match 会拿旧值。
                campaign.status = "running"
                campaign.version += 1
                session.flush()
                _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    expected_resource_version=campaign.version,
                )
            created, remaining = _materialize_batch(
                session,
                campaign=campaign,
                template=template,
                settings=settings,
                renew=lambda: _renew_lease(tenant_id, job_id, generation),
            )
            now = _now()
            if remaining == 0 and not _has_unfinished_messages(
                session, tenant_id, campaign_id
            ):
                # 所有收件人都物化且没有未终结消息：running -> completed + Job 收口。
                campaign.status = "completed"
                campaign.version += 1
                applied = _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="succeeded",
                    error_code=None,
                    lease_until=None,
                    next_retry_at=None,
                    attempt=0,
                    expected_resource_version=campaign.version,
                )
            else:
                # 还有待物化收件人或未终结消息：retrying，到下一次检查再收口。
                applied = _cas_update_job(
                    session,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    generation=generation,
                    status="retrying",
                    error_code=None,
                    lease_until=None,
                    next_retry_at=now + timedelta(seconds=_COMPLETION_POLL_SECONDS),
                    attempt=0,
                )
            if not applied:
                session.rollback()
                return False
            session.commit()
            logger.info(
                "campaign dispatch batch",
                extra={
                    "event": "campaign_dispatch_batch",
                    "campaign_id": campaign_id,
                    "job_id": job_id,
                    "batch_created": created,
                    "batch_remaining": remaining,
                    "campaign_status": campaign.status,
                },
            )
            return True
    except Exception as exc:  # 批次异常：重锁 campaign 后按连续失败收口
        with db.session() as session:
            campaign = session.execute(
                select(Campaign)
                .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
                .with_for_update()
            ).scalar_one_or_none()
            job = session.execute(
                select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            ).scalar_one_or_none()
            if (
                campaign is None
                or job is None
                or job.lease_generation != generation
                or job.status != "running"
            ):
                return False
            applied = _batch_failure(
                session,
                tenant_id=tenant_id,
                job_id=job_id,
                generation=generation,
                attempt=job.attempt,
                campaign=campaign,
                exc=exc,
            )
            if applied:
                session.commit()
            else:
                session.rollback()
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
