"""F11.01-A campaign draft and validation domain service."""

import hashlib
import json
from datetime import UTC, timedelta
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    PROVIDER_CAPABILITY_UNSUPPORTED,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.modules.campaigns import cursor as campaign_cursor
from app.modules.campaigns import media as campaign_media
from app.modules.campaigns import dispatch as campaign_dispatch
from app.modules.campaigns import validation as validation_service
from app.modules.campaigns.models import (
    Campaign,
    CampaignRecipient,
    CampaignValidation,
)
from app.modules.connections.models import BusinessConnection
from app.modules.contact_imports.models import ContactImport
from app.modules.contacts.service import mask_phone
from app.modules.content_presets.models import ContentPreset
from app.modules.conversations.models import Contact, Message
from app.modules.developer.idempotency import (
    find_idempotency_record,
    is_idempotency_scope_conflict,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import JobRun, Tenant
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services import jobs as jobs_service
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.message_templates.models import MessageTemplate

_NOT_FOUND = "活动不存在"
_VALIDATION_TTL = timedelta(minutes=15)


def _view(row: Campaign) -> dict[str, Any]:
    preset_snapshot = _preset_snapshot_view(
        row.content.get("content_preset")
        if (
            row.content_preset_id is not None
            and row.content_preset_version is not None
            and isinstance(row.content, dict)
        )
        else None
    )
    return {
        "id": row.id,
        "connection_id": row.connection_id,
        "message_template_id": row.message_template_id,
        "name": row.name,
        "locale": row.locale,
        "variable_bindings": row.variable_bindings,
        "recipient_filter": row.audience,
        "content_preset_id": row.content_preset_id,
        "content_preset_version": row.content_preset_version,
        "content_preset_snapshot": preset_snapshot,
        "status": row.status,
        "scheduled_at": row.scheduled_at,
        "config_hash": row.config_hash,
        "version": row.version,
    }


def _canonical_tags(tags: list[str]) -> list[str]:
    result: list[str] = []
    for raw in tags:
        value = raw.strip()
        if not 1 <= len(value) <= 40:
            raise ServiceError(
                VALIDATION_FAILED,
                "每个标签必须为 1-40 个字符",
                status_code=422,
            )
        if value not in result:
            result.append(value)
    return result


def _validate_template_and_import(
    *,
    tenant_id: str,
    connection_id: str,
    template_id: str,
    import_id: str | None,
    bindings: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    with db.session() as session:
        connection = session.get(BusinessConnection, (tenant_id, connection_id))
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "连接不存在", status_code=404)
        template = session.get(MessageTemplate, (tenant_id, template_id))
        if template is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "消息模板不存在", status_code=404)
        if template.connection_id != connection_id:
            raise ServiceError(VALIDATION_FAILED, "模板不属于该连接", status_code=422)
        if template.approval != "approved":
            raise ServiceError(VALIDATION_FAILED, "消息模板未获上游批准", status_code=422)
        template_keys = set(template.body_schema.get("variables", {}).keys())
        if set(bindings.keys()) != template_keys:
            raise ServiceError(
                VALIDATION_FAILED,
                "变量绑定必须与模板变量一致",
                status_code=422,
            )
        audience: dict[str, Any] = {}
        if import_id:
            imported = session.get(ContactImport, (tenant_id, import_id))
            if imported is None:
                raise ServiceError(RESOURCE_NOT_FOUND, "导入记录不存在", status_code=404)
            if imported.status != "completed":
                raise ServiceError(
                    VALIDATION_FAILED,
                    "导入记录尚未完成",
                    status_code=422,
                )
            audience["import_id"] = import_id
        return template.body_schema, audience


def _canonical_payload(
    *,
    name: str,
    connection_id: str,
    template_id: str,
    locale: str,
    bindings: dict[str, Any],
    recipient_filter: dict[str, Any],
    content_preset_id: str | None,
    content_preset_version: int | None,
) -> str:
    return json.dumps(
        {
            "name": name,
            "connection_id": connection_id,
            "message_template_id": template_id,
            "locale": locale,
            "variable_bindings": bindings,
            "recipient_filter": recipient_filter,
            "content_preset_id": content_preset_id,
            "content_preset_version": content_preset_version,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _config_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode()).hexdigest()


def _prepare_audience(recipient_filter: dict[str, Any]) -> dict[str, Any]:
    audience: dict[str, Any] = {}
    tags = _canonical_tags(recipient_filter.get("tags") or [])
    if tags:
        audience["tags"] = sorted(tags)
    contact_ids = list(
        dict.fromkeys(str(value) for value in recipient_filter.get("contact_ids") or [])
    )
    if contact_ids:
        audience["contact_ids"] = sorted(contact_ids)
    import_id = recipient_filter.get("import_id")
    if import_id:
        audience["import_id"] = str(import_id)
    return audience


def _resolve_content_preset(
    session: Any,
    *,
    tenant_id: str,
    preset_id: str,
    preset_version: int,
) -> dict[str, Any]:
    preset = session.get(ContentPreset, (tenant_id, preset_id))
    if preset is None:
        raise ServiceError(RESOURCE_NOT_FOUND, "内容预设不存在", status_code=404)
    if not preset.enabled:
        raise ServiceError(VALIDATION_FAILED, "内容预设已归档", status_code=422)
    if preset.version != preset_version:
        raise ServiceError(STATE_CONFLICT, "内容预设版本已变化", status_code=409)
    return {
        "id": preset.id,
        "version": preset.version,
        "name": preset.name,
        "body": preset.body,
        "locale": preset.locale,
        "variable_keys": preset.variable_keys,
        "media_file_id": preset.media_file_id,
    }


def _preset_snapshot_view(snapshot: Any) -> Any:
    """旧快照没有 media_file_id 键：读取时补 null，快照本身仍不可变。"""

    if not isinstance(snapshot, dict):
        return snapshot
    if "media_file_id" in snapshot:
        return snapshot
    return {**snapshot, "media_file_id": None}


def _require_media_variable_subset(
    preset_snapshot: dict[str, Any] | None,
    template_body: dict[str, Any],
) -> None:
    """F11.01-C：带媒体预设的 variable_keys 必须是模板声明变量的子集。

    caption 与该收件人共用同一份变量快照，多出来的键没有人能渲染。
    """

    if not preset_snapshot or preset_snapshot.get("media_file_id") is None:
        return
    declared = set(template_body.get("variables", {}).keys())
    if not set(preset_snapshot.get("variable_keys") or ()) <= declared:
        raise ServiceError(
            VALIDATION_FAILED,
            "带媒体预设的变量必须是模板声明变量的子集",
            status_code=422,
        )


def list_campaigns(
    tenant_id: str,
    *,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session,
            Campaign,
            tenant_id,
            limit=limit,
            cursor=cursor,
        )
        return [_view(row) for row in rows], next_cursor


def get_campaign(tenant_id: str, campaign_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.get(Campaign, (tenant_id, campaign_id))
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def create_campaign(
    tenant_id: str,
    member_id: str,
    *,
    name: str,
    connection_id: str,
    template_id: str,
    locale: str,
    bindings: dict[str, Any],
    recipient_filter: dict[str, Any],
    content_preset_id: str | None,
    content_preset_version: int | None,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    audience = _prepare_audience(recipient_filter)
    payload = _canonical_payload(
        name=name,
        connection_id=connection_id,
        template_id=template_id,
        locale=locale,
        bindings=bindings,
        recipient_filter=audience,
        content_preset_id=content_preset_id,
        content_preset_version=content_preset_version,
    )
    request_hash = _config_hash(payload)
    template_body, import_audience = _validate_template_and_import(
        tenant_id=tenant_id,
        connection_id=connection_id,
        template_id=template_id,
        import_id=audience.get("import_id"),
        bindings=bindings,
    )
    audience.update(import_audience)
    with db.session() as session:
        for attempt in range(2):
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="campaign.create",
                key=idempotency_key,
                request_hash=request_hash,
                conflict_message="幂等键已用于不同请求",
            )
            if existing is not None:
                return get_campaign(tenant_id, existing.resource_id or ""), False
            preset_snapshot = (
                _resolve_content_preset(
                    session,
                    tenant_id=tenant_id,
                    preset_id=content_preset_id,
                    preset_version=content_preset_version,
                )
                if content_preset_id is not None and content_preset_version is not None
                else None
            )
            _require_media_variable_subset(preset_snapshot, template_body)
            campaign_content: dict[str, Any] = (
                {"message_template": template_body, "content_preset": preset_snapshot}
                if preset_snapshot
                else template_body
            )
            row = Campaign(
                tenant_id=tenant_id,
                connection_id=connection_id,
                message_template_id=template_id,
                created_by=member_id,
                name=name,
                locale=locale,
                content=campaign_content,
                audience=audience,
                variable_bindings=bindings,
                source_import_id=audience.get("import_id"),
                content_preset_id=content_preset_id,
                content_preset_version=content_preset_version,
                config_hash=request_hash,
                status="draft",
            )
            session.add(row)
            session.flush()
            session.add(
                IdempotencyRecord(
                    tenant_id=tenant_id,
                    actor_type="member",
                    actor_id=member_id,
                    operation="campaign.create",
                    key=idempotency_key,
                    request_hash=request_hash,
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
                    operation="campaign.create",
                    key=idempotency_key,
                    request_hash=request_hash,
                    conflict_message="幂等键已用于不同请求",
                )
                if existing is None:
                    if attempt == 0:
                        # 过期记录在冲突回读时被删除；重试一次走正常创建。
                        continue
                    raise ServiceError(
                        STATE_CONFLICT,
                        "活动创建请求冲突",
                        status_code=409,
                    ) from exc
                return get_campaign(tenant_id, existing.resource_id or ""), False
            return _view(row), True
        raise ServiceError(STATE_CONFLICT, "活动创建请求冲突", status_code=409)


def patch_campaign(
    tenant_id: str,
    campaign_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(Campaign)
            .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.status != "draft":
            raise ServiceError(STATE_CONFLICT, "只有草稿可以修改", status_code=409)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "活动版本已变化", status_code=409)
        name = changes.get("name", row.name)
        connection_id = str(changes.get("connection_id", row.connection_id))
        template_id = str(changes.get("message_template_id", row.message_template_id))
        locale = changes.get("locale", row.locale)
        bindings = changes.get("variable_bindings", row.variable_bindings)
        recipient_filter = changes.get("recipient_filter", row.audience)
        audience = _prepare_audience(recipient_filter)
        preset_changed = (
            "content_preset_id" in changes or "content_preset_version" in changes
        )
        content_preset_id = changes.get(
            "content_preset_id",
            row.content_preset_id,
        )
        content_preset_version = changes.get(
            "content_preset_version",
            row.content_preset_version,
        )
        payload = _canonical_payload(
            name=name,
            connection_id=connection_id,
            template_id=template_id,
            locale=locale,
            bindings=bindings,
            recipient_filter=audience,
            content_preset_id=content_preset_id,
            content_preset_version=content_preset_version,
        )
        template_body, import_audience = _validate_template_and_import(
            tenant_id=tenant_id,
            connection_id=connection_id,
            template_id=template_id,
            import_id=audience.get("import_id"),
            bindings=bindings,
        )
        audience.update(import_audience)
        preset_snapshot: dict[str, Any] | None = None
        if content_preset_id is not None and content_preset_version is not None:
            existing_snapshot = (
                row.content.get("content_preset")
                if isinstance(row.content, dict)
                else None
            )
            if (
                not preset_changed
                or (
                    content_preset_id == row.content_preset_id
                    and content_preset_version == row.content_preset_version
                )
            ):
                preset_snapshot = _preset_snapshot_view(existing_snapshot)
            else:
                preset_snapshot = _resolve_content_preset(
                    session,
                    tenant_id=tenant_id,
                    preset_id=content_preset_id,
                    preset_version=content_preset_version,
                )
        _require_media_variable_subset(preset_snapshot, template_body)
        campaign_content: dict[str, Any] = (
            {"message_template": template_body, "content_preset": preset_snapshot}
            if preset_snapshot
            else template_body
        )
        row.name = name
        row.connection_id = connection_id
        row.message_template_id = template_id
        row.locale = locale
        row.content = campaign_content
        row.audience = audience
        row.variable_bindings = bindings
        row.source_import_id = audience.get("import_id")
        row.content_preset_id = content_preset_id
        row.content_preset_version = content_preset_version
        row.config_hash = _config_hash(payload)
        row.validation_hash = None
        row.validation_expires_at = None
        row.version += 1
        session.commit()
        return _view(row)


def validate_campaign(
    tenant_id: str,
    member_id: str,
    campaign_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    with db.session() as session:
        row = session.execute(
            select(Campaign)
            .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "活动版本已变化", status_code=409)
        request_hash = hashlib.sha256(
            json.dumps(
                {"campaign_id": campaign_id, "version": row.version},
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        existing = find_idempotency_record(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="campaign.validate",
            key=idempotency_key,
            request_hash=request_hash,
            conflict_message="幂等键已用于不同请求",
        )
        if existing is not None:
            return jobs_service.get_job(tenant_id, existing.resource_id or ""), False
        if row.status != "draft":
            raise ServiceError(STATE_CONFLICT, "只有草稿可以验证", status_code=409)
        run = JobRun(
            tenant_id=tenant_id,
            kind="campaign_validate",
            resource_type="campaign",
            resource_id=campaign_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=row.version,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
        )
        session.add(run)
        session.flush()
        validation = CampaignValidation(
            tenant_id=tenant_id,
            campaign_id=campaign_id,
            job_id=run.id,
            campaign_version=row.version,
            config_hash=row.config_hash,
            expires_at=now() + _VALIDATION_TTL,
            errors=[],
        )
        session.add(validation)
        session.flush()
        run.result_resource_type = "campaign_validation"
        run.result_resource_id = validation.id
        row.status = "validating"
        # 新 validation 一旦开始，旧成功结果立即失效；worker 即使随后失败，
        # 也不能让上一轮预览或 token 重新变成“当前结果”。
        row.validation_hash = None
        row.validation_expires_at = validation.expires_at
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="campaign.validate",
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=run.id,
                http_status=202,
                expires_at=now() + timedelta(hours=24),
            )
        )
        session.commit()
        return jobs_service.get_job(tenant_id, run.id), True


def get_validation(
    tenant_id: str,
    campaign_id: str,
    validation_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(CampaignValidation).where(
                CampaignValidation.tenant_id == tenant_id,
                CampaignValidation.campaign_id == campaign_id,
                CampaignValidation.id == validation_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "验证结果不存在", status_code=404)
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        if campaign is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.id == row.job_id,
            )
        ).scalar_one_or_none()
        if job is None or job.status != "succeeded":
            raise ServiceError(STATE_CONFLICT, "验证任务尚未成功完成", status_code=409)
        if (
            campaign.version != row.campaign_version
            or campaign.config_hash != row.config_hash
            or campaign.validation_hash != row.config_hash
        ):
            raise ServiceError(STATE_CONFLICT, "验证结果已因活动变化失效", status_code=409)
        if row.expires_at <= now():
            raise ServiceError(STATE_CONFLICT, "验证结果已过期", status_code=409)
        token = validation_service.validation_token(
            validation_id=row.id,
            campaign_id=campaign_id,
            campaign_version=row.campaign_version,
            config_hash=row.config_hash,
            expires_at=row.expires_at,
        )
        return {
            "id": row.id,
            "campaign_id": campaign_id,
            "campaign_version": row.campaign_version,
            "config_hash": row.config_hash,
            "validation_token": token,
            "expires_at": iso(row.expires_at),
            "eligible_count": row.eligible_count,
            "suppressed_count": row.suppressed_count,
            "errors": row.errors,
            "campaign": _view(campaign),
        }


def list_recipient_previews(
    tenant_id: str,
    campaign_id: str,
    *,
    contact_id: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        if campaign is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if (
            campaign.status != "draft"
            or campaign.validation_hash != campaign.config_hash
            or campaign.validation_expires_at is None
            or campaign.validation_expires_at <= now()
        ):
            raise ServiceError(STATE_CONFLICT, "当前没有可用预检结果", status_code=409)
        anchor = (
            campaign_cursor.decode_recipient_preview_cursor(
                cursor,
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                config_hash=campaign.config_hash,
                contact_id=contact_id,
            )
            if cursor
            else None
        )
        if anchor is not None:
            anchor_conditions = [
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == campaign_id,
                CampaignRecipient.contact_id == anchor,
            ]
            if contact_id:
                anchor_conditions.append(CampaignRecipient.contact_id == contact_id)
            anchor_exists = session.execute(
                select(CampaignRecipient.id).where(*anchor_conditions).limit(1)
            ).scalar_one_or_none()
            if anchor_exists is None:
                raise ServiceError(INVALID_REQUEST, "cursor 无效", status_code=400)
        conditions = [
            CampaignRecipient.tenant_id == tenant_id,
            CampaignRecipient.campaign_id == campaign_id,
            Contact.erased_at.is_(None),
        ]
        if contact_id:
            conditions.append(CampaignRecipient.contact_id == contact_id)
        if anchor:
            conditions.append(CampaignRecipient.contact_id > anchor)
        rows = list(
            session.execute(
                select(CampaignRecipient, Contact)
                .join(
                    Contact,
                    (Contact.tenant_id == CampaignRecipient.tenant_id)
                    & (Contact.id == CampaignRecipient.contact_id),
                )
                .where(*conditions)
                .order_by(CampaignRecipient.contact_id)
                .limit(limit + 1)
            ).all()
        )
        if contact_id and not rows:
            raise ServiceError(RESOURCE_NOT_FOUND, "收件人不在当前预检结果中", status_code=404)
        page = rows[:limit]
        rendered = []
        for recipient, contact in page:
            missing = (
                sorted(
                    set(campaign.variable_bindings)
                    - set(recipient.variable_snapshot)
                )
                if recipient.reason_code == "variable_missing"
                else []
            )
            rendered.append(
                {
                    "contact_id": recipient.contact_id,
                    "display_name": contact.display_name or "未命名联系人",
                    "phone_masked": mask_phone(contact.phone_e164) or "",
                    "eligibility": recipient.eligibility,
                    "reason_code": recipient.reason_code,
                    "variables": recipient.variable_snapshot,
                    "missing_variables": missing,
                    "snapshot_hash": recipient.rendered_hash,
                }
            )
        next_cursor = (
            campaign_cursor.encode_recipient_preview_cursor(
                page[-1][0].contact_id,
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                config_hash=campaign.config_hash,
                contact_id=contact_id,
            )
            if len(rows) > limit
            else None
        )
        return rendered, next_cursor


# --- F11.02：pause / resume / cancel（SM06） ---------------------------------
# 合法迁移见 docs/architecture/STATES.md SM06：scheduled/running -> paused；
# paused -> scheduled（未来时间）或 running（立即）；非终态 -> cancelled。
_PAUSABLE_STATUSES = frozenset({"scheduled", "running"})
_CANCELLABLE_STATUSES = frozenset(
    {"draft", "validating", "scheduled", "running", "paused"}
)


def _locked_campaign(
    session: Any,
    tenant_id: str,
    campaign_id: str,
    expected_version: int,
) -> Campaign:
    row = session.execute(
        select(Campaign)
        .where(Campaign.tenant_id == tenant_id, Campaign.id == campaign_id)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    if row.version != expected_version:
        raise ServiceError(VERSION_CONFLICT, "活动版本已变化", status_code=409)
    return row


def pause_campaign(
    tenant_id: str,
    campaign_id: str,
    *,
    expected_version: int,
) -> dict[str, Any]:
    """scheduled/running -> paused；暂停只停止新领取，已发出的不撤回。"""

    with db.session() as session:
        row = _locked_campaign(session, tenant_id, campaign_id, expected_version)
        if row.status not in _PAUSABLE_STATUSES:
            raise ServiceError(
                STATE_CONFLICT,
                "只有已排期或发送中的活动可以暂停",
                status_code=409,
            )
        row.status = "paused"
        row.version += 1
        # SM06：pause 在同一事务把 Job park 到 retrying + CAMPAIGN_PAUSED、
        # 清租约、next_retry_at=null，并把 generation+1 使在跑的 worker 立即失效。
        _park_dispatch_job(
            session,
            row,
            error_code="CAMPAIGN_PAUSED",
            next_retry_at=None,
        )
        session.commit()
        return _view(row)


def _resume_prerequisites(session: Any, tenant_id: str, row: Campaign) -> None:
    """resume 前置复核：租户/连接/模板任一失效就拒绝，不改活动状态。"""

    tenant = session.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise ServiceError(STATE_CONFLICT, "租户当前不可发送", status_code=409)
    connection = session.execute(
        select(BusinessConnection).where(
            BusinessConnection.tenant_id == tenant_id,
            BusinessConnection.id == row.connection_id,
        )
    ).scalar_one_or_none()
    if connection is None or connection.status != "active":
        raise ServiceError(STATE_CONFLICT, "连接当前不可发送", status_code=409)
    template = session.execute(
        select(MessageTemplate).where(
            MessageTemplate.tenant_id == tenant_id,
            MessageTemplate.id == row.message_template_id,
        )
    ).scalar_one_or_none()
    if template is None or template.approval != "approved":
        raise ServiceError(STATE_CONFLICT, "模板当前不可发送", status_code=409)
    # 模板漂移：resume 必须复核 external_id 与模板体仍等于活动创建时的快照。
    if not campaign_dispatch.template_matches_campaign(template, row):
        raise ServiceError(STATE_CONFLICT, "模板已变更，需重新验证活动", status_code=409)


def resume_campaign(
    tenant_id: str,
    campaign_id: str,
    *,
    expected_version: int,
    scheduled_at: Any = None,
    authorized_by: str | None = None,
) -> dict[str, Any]:
    """paused -> scheduled（未来）或 running（立即）；重新校验在领取侧再做。"""

    with db.session() as session:
        row = _locked_campaign(session, tenant_id, campaign_id, expected_version)
        if row.status != "paused":
            raise ServiceError(STATE_CONFLICT, "只有已暂停的活动可以恢复", status_code=409)
        _resume_prerequisites(session, tenant_id, row)
        target_at = scheduled_at if scheduled_at is not None else row.scheduled_at
        if target_at is not None and target_at.tzinfo is not None:
            # 入参可能带时区（ISO 8601），库里统一存 naive UTC。
            target_at = target_at.astimezone(UTC).replace(tzinfo=None)
        if target_at is not None and target_at > now():
            row.status = "scheduled"
            row.scheduled_at = target_at
        else:
            row.status = "running"
            row.scheduled_at = target_at
        row.authorized_by = authorized_by
        row.version += 1
        # SM06：resume 复用同一 Job，next_retry_at 按新 scheduled_at（未来）或 now。
        _park_dispatch_job(
            session,
            row,
            error_code=None,
            next_retry_at=(
                row.scheduled_at if row.status == "scheduled" else now()
            ),
        )
        session.commit()
        return _view(row)


def cancel_campaign(
    tenant_id: str,
    campaign_id: str,
    *,
    expected_version: int,
    authorized_by: str | None = None,
) -> dict[str, Any]:
    """非终态 -> cancelled；保留已接受的收件人结果，不再产生新领取。"""

    with db.session() as session:
        row = _locked_campaign(session, tenant_id, campaign_id, expected_version)
        if row.status not in _CANCELLABLE_STATUSES:
            raise ServiceError(STATE_CONFLICT, "活动已终结，不能取消", status_code=409)
        row.status = "cancelled"
        row.version += 1
        _cancel_dispatch_job(session, row, member_id=authorized_by)
        session.commit()
        return _view(row)


# --- F11.01-B：schedule 与 campaign_dispatch Job ------------------------------
_DISPATCH_KIND = "campaign_dispatch"
_NOT_READY = "活动尚未通过验证"


def _latest_succeeded_validation(
    session: Any, *, tenant_id: str, campaign_id: str
) -> CampaignValidation | None:
    return session.execute(
        select(CampaignValidation)
        .join(
            JobRun,
            (JobRun.tenant_id == CampaignValidation.tenant_id)
            & (JobRun.id == CampaignValidation.job_id),
        )
        .where(
            CampaignValidation.tenant_id == tenant_id,
            CampaignValidation.campaign_id == campaign_id,
            JobRun.status == "succeeded",
        )
        .order_by(CampaignValidation.created_at.desc(), CampaignValidation.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _validation_ready(
    validation: CampaignValidation,
    campaign: Campaign,
    token: str,
) -> bool:
    if not validation.validation_token_hash:
        return False
    if hashlib.sha256(token.encode()).hexdigest() != validation.validation_token_hash:
        return False
    if validation.expires_at <= now():
        return False
    if (
        validation.campaign_version != campaign.version
        or validation.config_hash != campaign.config_hash
    ):
        return False
    return not validation.errors and validation.eligible_count > 0


def _dispatch_job(session: Any, *, tenant_id: str, campaign_id: str) -> JobRun | None:
    return session.execute(
        select(JobRun)
        .where(
            JobRun.tenant_id == tenant_id,
            JobRun.kind == _DISPATCH_KIND,
            JobRun.resource_type == "campaign",
            JobRun.resource_id == campaign_id,
        )
        .order_by(JobRun.created_at, JobRun.id)
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()


def _ensure_dispatch_job(
    session: Any,
    campaign: Campaign,
    *,
    member_id: str,
    next_retry_at: Any,
) -> JobRun:
    """一个活动一个 campaign_dispatch Job：锁内创建或复用。"""

    job = _dispatch_job(session, tenant_id=campaign.tenant_id, campaign_id=campaign.id)
    if job is None:
        job = JobRun(
            tenant_id=campaign.tenant_id,
            kind=_DISPATCH_KIND,
            resource_type="campaign",
            resource_id=campaign.id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=campaign.version,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
            next_retry_at=next_retry_at,
        )
        session.add(job)
        session.flush()
        return job
    job.expected_resource_version = campaign.version
    job.next_retry_at = next_retry_at
    if job.status in {"cancelled", "failed", "succeeded"}:
        job.status = "pending"
        job.attempt = 0
        job.error_code = None
        job.cancel_requested_at = None
        job.cancel_requested_by = None
    return job


def _park_dispatch_job(
    session: Any,
    campaign: Campaign,
    *,
    error_code: str | None,
    next_retry_at: Any,
) -> None:
    """把 dispatch Job 停在 retrying：清租约、generation+1，让在跑的 worker 丢代。"""

    job = _dispatch_job(session, tenant_id=campaign.tenant_id, campaign_id=campaign.id)
    if job is None or job.status not in {"pending", "retrying", "running"}:
        return
    job.status = "retrying"
    job.error_code = error_code
    job.lease_until = None
    job.next_retry_at = next_retry_at
    job.lease_generation += 1
    job.expected_resource_version = campaign.version


def _sync_dispatch_expected_version(session: Any, campaign: Campaign) -> None:
    job = _dispatch_job(session, tenant_id=campaign.tenant_id, campaign_id=campaign.id)
    if job is not None and job.status in {"pending", "retrying", "running"}:
        job.expected_resource_version = campaign.version


def schedule_campaign(
    tenant_id: str,
    member_id: str,
    campaign_id: str,
    *,
    expected_version: int,
    validation_token: str,
    scheduled_at: Any,
) -> dict[str, Any]:
    """draft -> scheduled；锁内校验最新 succeeded validation 并创建唯一派发 Job。"""

    with db.session() as session:
        row = _locked_campaign(session, tenant_id, campaign_id, expected_version)
        if row.status != "draft":
            raise ServiceError(STATE_CONFLICT, "只有草稿可以排期", status_code=409)
        validation = _latest_succeeded_validation(
            session, tenant_id=tenant_id, campaign_id=campaign_id
        )
        if validation is None or not _validation_ready(validation, row, validation_token):
            raise ServiceError("CAMPAIGN_NOT_READY", _NOT_READY, status_code=409)
        # F11.01-C：媒体活动在排期时就 fail-closed，且失败前不写任何行。
        if campaign_media.campaign_media_file_id(row) is not None:
            capability = campaign_media.connection_send_media(
                session,
                tenant_id=tenant_id,
                connection_id=row.connection_id,
            )
            if capability != "supported":
                raise ServiceError(
                    PROVIDER_CAPABILITY_UNSUPPORTED,
                    "渠道不支持媒体发送",
                    status_code=409,
                )
        target = scheduled_at
        if target.tzinfo is not None:
            target = target.astimezone(UTC).replace(tzinfo=None)
        row.status = "scheduled"
        row.scheduled_at = target
        row.authorized_by = member_id
        row.version += 1
        _ensure_dispatch_job(session, row, member_id=member_id, next_retry_at=target)
        session.commit()
        return _view(row)


def _cancel_dispatch_job(
    session: Any, campaign: Campaign, *, member_id: str | None
) -> None:
    """pending/retrying 或租约过期的 running 直接 cancelled；有效租约只写取消请求。"""

    job = _dispatch_job(session, tenant_id=campaign.tenant_id, campaign_id=campaign.id)
    if job is None or job.status not in {"pending", "retrying", "running"}:
        return
    lease_live = job.status == "running" and (
        job.lease_until is not None and job.lease_until > now()
    )
    if lease_live:
        job.cancel_requested_at = now()
        job.cancel_requested_by = member_id
        job.expected_resource_version = campaign.version
        return
    job.status = "cancelled"
    job.lease_until = None
    job.expected_resource_version = campaign.version


# --- F11.03 活动报告：全部只读派生，不写行、不调 provider、不缓存 ---
# 状态派生与计数共用同一个 SQL 表达式，避免 count 与明细两套口径漂移。
_REPORT_BUCKETS = (
    "queued",
    "submitting",
    "retry_wait",
    "accepted",
    "delivered",
    "read",
    "failed",
    "unknown",
    "cancelled",
)
# message.status 落在除 queued 外的八桶时直接采用；其余（NULL/未知值）归 unknown。
_REPORT_MESSAGE_STATUSES = frozenset(_REPORT_BUCKETS) - {"queued"}
_REPORT_TIMELINE_KINDS = ("campaign_validate", "campaign_dispatch")
_REPORT_TIMELINE_LIMIT = 50


def _recipient_status_expression() -> Any:
    """明细/计数的唯一状态派生规则（API11 F11.03 段逐字实现）。"""

    return case(
        (CampaignRecipient.eligibility == "pending", "pending"),
        (CampaignRecipient.eligibility == "suppressed", "suppressed"),
        (CampaignRecipient.message_id.is_(None), "queued"),
        (Message.id.is_(None), "queued"),
        (Message.status == "queued", "queued"),
        (Message.status.in_(tuple(_REPORT_MESSAGE_STATUSES)), Message.status),
        else_="unknown",
    )


def _recipient_report_statement(*entities: Any) -> Any:
    """收件人行 LEFT JOIN 消息：message_id 为空或消息缺失的行都不许被丢。"""

    return (
        select(*entities)
        .select_from(CampaignRecipient)
        .outerjoin(
            Message,
            and_(
                Message.tenant_id == CampaignRecipient.tenant_id,
                Message.id == CampaignRecipient.message_id,
            ),
        )
    )


def _timeline_event(row: JobRun) -> dict[str, Any]:
    return {
        "job_id": row.id,
        "kind": row.kind,
        "status": row.status,
        "attempt": row.attempt,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "error_code": row.error_code,
    }


def _recipient_report_view(
    recipient: CampaignRecipient,
    message: Message | None,
    status: str,
) -> dict[str, Any]:
    if message is not None and message.error_code:
        reason_code: str | None = message.error_code
    else:
        reason_code = recipient.reason_code
    return {
        "contact_id": recipient.contact_id,
        "step": recipient.step,
        "eligibility": recipient.eligibility,
        "status": status,
        "reason_code": reason_code,
        "message_id": recipient.message_id,
        "occurred_at": message.occurred_at if message is not None else None,
        "status_updated_at": message.updated_at if message is not None else None,
    }


def campaign_report(tenant_id: str, campaign_id: str) -> dict[str, Any]:
    with db.session() as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        if campaign is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        bucket = _recipient_status_expression()
        rows = session.execute(
            _recipient_report_statement(bucket, func.count())
            .where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == campaign_id,
            )
            .group_by(bucket)
        ).all()
        counts = {name: 0 for name in ("pending", "suppressed", *_REPORT_BUCKETS)}
        for name, total in rows:
            counts[str(name)] = int(total)
        eligible = sum(counts[name] for name in _REPORT_BUCKETS)
        selected = counts["pending"] + counts["suppressed"] + eligible
        job_rows = list(
            session.execute(
                select(JobRun)
                .where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.resource_id == campaign_id,
                    JobRun.kind.in_(_REPORT_TIMELINE_KINDS),
                )
                .order_by(JobRun.created_at, JobRun.id)
                .limit(_REPORT_TIMELINE_LIMIT + 1)
            ).scalars()
        )
        return {
            "campaign_id": campaign.id,
            "campaign_status": campaign.status,
            "scheduled_at": campaign.scheduled_at,
            "completed": campaign.status == "completed",
            "counts": {
                "selected": selected,
                "eligible": eligible,
                "suppressed": counts["suppressed"],
                "pending": counts["pending"],
                "queued": counts["queued"],
                "submitting": counts["submitting"],
                "retry_wait": counts["retry_wait"],
                "accepted": counts["accepted"],
                "delivered": counts["delivered"],
                "delivered_total": counts["delivered"] + counts["read"],
                "read": counts["read"],
                "failed": counts["failed"],
                "unknown": counts["unknown"],
                "cancelled": counts["cancelled"],
            },
            "timeline": [
                _timeline_event(row) for row in job_rows[:_REPORT_TIMELINE_LIMIT]
            ],
            "timeline_truncated": len(job_rows) > _REPORT_TIMELINE_LIMIT,
        }


def list_recipient_report(
    tenant_id: str,
    campaign_id: str,
    *,
    status: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        if campaign is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        bucket = _recipient_status_expression()
        conditions: list[Any] = [
            CampaignRecipient.tenant_id == tenant_id,
            CampaignRecipient.campaign_id == campaign_id,
        ]
        if status is not None:
            conditions.append(bucket == status)
        anchor = (
            campaign_cursor.decode_recipient_report_cursor(
                cursor,
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                status=status,
            )
            if cursor
            else None
        )
        if anchor is not None:
            anchor_contact, anchor_step = anchor
            anchor_exists = session.execute(
                _recipient_report_statement(CampaignRecipient.id)
                .where(
                    *conditions,
                    CampaignRecipient.contact_id == anchor_contact,
                    CampaignRecipient.step == anchor_step,
                )
                .limit(1)
            ).scalar_one_or_none()
            if anchor_exists is None:
                raise ServiceError(INVALID_REQUEST, "cursor 无效", status_code=400)
            conditions.append(
                or_(
                    CampaignRecipient.contact_id > anchor_contact,
                    and_(
                        CampaignRecipient.contact_id == anchor_contact,
                        CampaignRecipient.step > anchor_step,
                    ),
                )
            )
        rows = session.execute(
            _recipient_report_statement(CampaignRecipient, Message, bucket)
            .where(*conditions)
            .order_by(CampaignRecipient.contact_id, CampaignRecipient.step)
            .limit(limit + 1)
        ).all()
        page = rows[:limit]
        data = [
            _recipient_report_view(recipient, message, str(report_status))
            for recipient, message, report_status in page
        ]
        next_cursor = (
            campaign_cursor.encode_recipient_report_cursor(
                page[-1][0].contact_id,
                page[-1][0].step,
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                status=status,
            )
            if len(rows) > limit
            else None
        )
        return data, next_cursor
