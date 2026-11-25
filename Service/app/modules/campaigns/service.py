"""F11.01-A campaign draft and validation domain service."""

import hashlib
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.modules.campaigns import cursor as campaign_cursor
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
from app.modules.conversations.models import Contact
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import JobRun
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services import jobs as jobs_service
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.message_templates.models import MessageTemplate

_NOT_FOUND = "活动不存在"
_VALIDATION_TTL = timedelta(minutes=15)


def _view(row: Campaign) -> dict[str, Any]:
    preset_snapshot = (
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


def _is_idempotency_scope_conflict(exc: IntegrityError) -> bool:
    # 只有 campaign.create 幂等作用域唯一键可回读；外键和其他完整性错误必须保留 5xx。
    original = exc.orig
    args = getattr(original, "args", ())
    if not isinstance(args, tuple) or len(args) < 2:
        return False
    return args[0] == 1062 and "uq_idempotency_records_scope" in str(args[1])


def _active_idempotency_record(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    operation: str,
    key: str,
) -> IdempotencyRecord | None:
    """读取未过期的幂等记录；过期记录删除后视为未命中（24h 窗口不得复用）。"""
    row = session.execute(
        select(IdempotencyRecord).where(
            IdempotencyRecord.tenant_id == tenant_id,
            IdempotencyRecord.actor_type == "member",
            IdempotencyRecord.actor_id == member_id,
            IdempotencyRecord.operation == operation,
            IdempotencyRecord.key == key,
        )
    ).scalar_one_or_none()
    if row is not None and row.expires_at <= now():
        # 并发过期重放时另一事务可能已删除同一行；按完整主键（tenant_id, id）条件删，
        # 避免只按 id 误删其他租户同 id 的记录，也避免 ORM 行数告警。
        session.execute(
            delete(IdempotencyRecord).where(
                IdempotencyRecord.tenant_id == tenant_id,
                IdempotencyRecord.id == row.id,
            )
        )
        session.flush()
        return None
    return row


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
    }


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
            existing = _active_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="campaign.create",
                key=idempotency_key,
            )
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ServiceError(
                        STATE_CONFLICT, "幂等键已用于不同请求", status_code=409
                    )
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
                if not _is_idempotency_scope_conflict(exc):
                    raise
                existing = _active_idempotency_record(
                    session,
                    tenant_id=tenant_id,
                    member_id=member_id,
                    operation="campaign.create",
                    key=idempotency_key,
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
                if existing.request_hash != request_hash:
                    raise ServiceError(
                        STATE_CONFLICT,
                        "幂等键已用于不同请求",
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
                preset_snapshot = existing_snapshot
            else:
                preset_snapshot = _resolve_content_preset(
                    session,
                    tenant_id=tenant_id,
                    preset_id=content_preset_id,
                    preset_version=content_preset_version,
                )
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
        existing = session.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.tenant_id == tenant_id,
                IdempotencyRecord.actor_type == "member",
                IdempotencyRecord.actor_id == member_id,
                IdempotencyRecord.operation == "campaign.validate",
                IdempotencyRecord.key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing:
            if existing.request_hash != request_hash:
                raise ServiceError(STATE_CONFLICT, "幂等键已用于不同请求", status_code=409)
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
