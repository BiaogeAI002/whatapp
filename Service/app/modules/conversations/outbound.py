"""F06.02A 文本回复入队、依据读取和最小额度预留。"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import (
    CONSENT_MISSING,
    MEDIA_FILE_NOT_READY,
    MEDIA_TOO_LARGE,
    MEDIA_TYPE_UNSUPPORTED,
    PROVIDER_CAPABILITY_UNSUPPORTED,
    RESOURCE_NOT_FOUND,
    SERVICE_WINDOW_CLOSED,
    STATE_CONFLICT,
    TEMPLATE_NOT_APPROVED,
    TEMPLATE_NOT_SENDABLE,
    VALIDATION_FAILED,
)
from app.integrations.providers.base import (
    ProviderAdapter,
    ProviderError,
    ProviderMediaSend,
    ProviderTemplateSend,
)
from app.modules.campaigns.models import Campaign
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contacts.models import ConsentEvent
from app.modules.contacts.service import marketing_withdrawn_at
from app.modules.conversations.message_secrets import (
    MessageSecretError,
    decrypt_recipient_snapshot,
    decrypt_template_snapshot,
    encrypt_recipient_snapshot,
    encrypt_template_snapshot,
    snapshot_context,
)
from app.modules.conversations.models import (
    Contact,
    Conversation,
    DeliveryAttempt,
    Message,
    MessagePolicyCheck,
)
from app.modules.conversations.receipts import match_unmatched_receipts
from app.modules.conversations.service import message_view
from app.modules.files.models import FileRecord
from app.modules.files.schemas import MESSAGE_ATTACHMENT_MIMES
from app.modules.files.storage import LocalPrivateStorage, StorageSecurityError
from app.modules.identity.models import Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError
from app.modules.message_templates.models import MessageTemplate
from app.modules.quotas.service import commit as quota_commit
from app.modules.quotas.service import (
    mark_reconciliation_required as quota_mark_reconciliation_required,
)
from app.modules.quotas.service import reserve_with_retry as quota_reserve
from app.modules.quotas.service import rollback as quota_rollback

POLICY_VERSION = "f06.02a-v1"
MESSAGE_METRIC = "messages"
_CONVERSATION_NOT_FOUND = "会话不存在"
# P0 §2：本地/mock 服务窗口假设，不是已认证 provider 规则；service 模板只允许
# 在可信入站后 N 小时内发送，N 由 Settings.template_service_window_hours 配置。
def _service_window(settings: Settings | None) -> timedelta:
    hours = (
        settings.template_service_window_hours
        if settings is not None
        else 24
    )
    return timedelta(hours=hours)
_TEMPLATE_CATEGORY_PURPOSE = {"utility": "service", "marketing": "marketing"}


@dataclass(frozen=True)
class OutboundClaim:
    tenant_id: str
    message_id: str
    attempt_id: str
    generation: int
    instance: str
    recipient: str
    text: str
    kind: str = "text"
    file_id: str | None = None
    caption: str | None = None
    template: ProviderTemplateSend | None = None


class _MediaUnavailable(Exception):
    """媒体字节或文件状态在 claim 之后已不可用；按确定失败收口。"""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _conversation_row(
    session: Session,
    tenant_id: str,
    conversation_id: str,
) -> Conversation | None:
    return session.execute(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == conversation_id,
        )
    ).scalar_one_or_none()


def list_reply_bases(
    tenant_id: str,
    conversation_id: str,
    *,
    limit: int,
    member_id: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """返回当前会话可用于 inbound_reply 的可信入站文本。"""

    with db.session() as session:
        conversation = _conversation_row(session, tenant_id, conversation_id)
        if conversation is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                _CONVERSATION_NOT_FOUND,
                status_code=404,
            )
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == conversation.connection_id,
            )
        ).scalar_one_or_none()
        contact = session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id == conversation.contact_id,
            )
        ).scalar_one_or_none()
        rows = list(
            session.execute(
                select(Message)
                .where(
                    Message.tenant_id == tenant_id,
                    Message.conversation_id == conversation_id,
                    Message.direction == "inbound",
                    Message.kind == "text",
                    Message.external_message_id.is_not(None),
                )
                .order_by(Message.seq.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        ready = bool(
            connection
            and connection.status == "active"
            and conversation.external_chat_id
            and contact
            and not contact.suppressed
            and contact.erased_at is None
        )
        template_bases: list[dict[str, Any]] | None = None
        provider = (
            session.get(ProviderConfig, (tenant_id, connection.provider_config_id))
            if connection
            else None
        )
        can_send = bool(
            member_id
            and "messages.send" in permissions(session, tenant_id, member_id)
        )
        now = _now()
        # 模板列表使用决策时点的有效撤回判定，不读共享 `suppressed` 列（该列含
        # 未来事件，方向保守）；隐私擦除仍由 `erased_at` 硬拒绝。
        effective_withdrawn = bool(
            contact is not None
            and marketing_withdrawn_at(
                session,
                tenant_id=tenant_id,
                contact_id=contact.id,
                at=now,
            )
        )
        template_ready = bool(
            connection
            and connection.status == "active"
            and conversation.external_chat_id
            and contact
            and contact.erased_at is None
            and not effective_withdrawn
        )
        if (
            template_ready
            and can_send
            and _effective_send_template(provider) == "supported"
        ):
            template_bases = []
            window = _service_window(settings)
            for row in rows:
                # 模板依据必须与会话同连接；text/media 的 bases 列表保持原样。
                if row.connection_id != conversation.connection_id:
                    continue
                naive_expiry = row.occurred_at + window
                if row.occurred_at <= now < naive_expiry:
                    template_bases.append(
                        {
                            "type": "inbound_reply",
                            "id": row.id,
                            # 库内统一存 UTC naive；API 显式带 UTC 偏移。
                            "expires_at": naive_expiry.replace(tzinfo=UTC),
                        }
                    )
            grant = _latest_marketing_grant(
                session,
                tenant_id=tenant_id,
                contact_id=conversation.contact_id,
            )
            if grant is not None and grant.action == "grant":
                template_bases.append(
                    {"type": "marketing_consent", "id": grant.id}
                )
        return {
            "conversation_id": conversation.id,
            "connection_ready": ready,
            "allowed_purposes": ["service"],
            "bases": [
                {
                    "type": "inbound_reply",
                    "id": row.id,
                    "body_preview": (row.body or "")[:160],
                    "occurred_at": row.occurred_at,
                }
                for row in rows
            ],
            "template_bases": template_bases,
        }


def _intent_hash(
    *,
    client_message_id: str,
    conversation_id: str,
    recipient: str,
    text: str,
    business_basis_id: str,
) -> str:
    canonical = json.dumps(
        {
            "client_message_id": client_message_id,
            "conversation_id": conversation_id,
            "recipient": recipient,
            "kind": "text",
            "purpose": "service",
            "business_basis_type": "inbound_reply",
            "business_basis_id": business_basis_id,
            "text": text,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _existing_intent(
    session: Session,
    tenant_id: str,
    member_id: str,
    client_message_id: str,
    intent_hash: str,
) -> Message | None:
    existing = session.execute(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.initiator_type == "member",
            Message.initiator_id == member_id,
            Message.client_message_id == client_message_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    if existing.intent_hash != intent_hash:
        raise ServiceError(
            STATE_CONFLICT,
            "client_message_id 已用于不同发送内容",
            status_code=409,
        )
    return existing


def enqueue_text_message(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    settings: Settings,
    client_message_id: str,
    text: str,
    business_basis_id: str,
) -> tuple[dict[str, Any], bool]:
    """持久化一条 inbound_reply 文本意图；重复意图返回原消息。

    校验顺序（D9 冻结，与媒体路径一致）：会话 404 → 依据 404 → **幂等重放**
    → 外部收件人/连接/联系人等可变发送状态 → 额度 → 入队。
    """

    now = _now()
    with db.session() as session:
        conversation = session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if conversation is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                _CONVERSATION_NOT_FOUND,
                status_code=404,
            )
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == conversation.connection_id,
            )
        ).scalar_one_or_none()
        contact = session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id == conversation.contact_id,
            )
        ).scalar_one_or_none()
        basis = session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == conversation_id,
                Message.id == business_basis_id,
                Message.direction == "inbound",
                Message.kind == "text",
                Message.external_message_id.is_not(None),
            )
        ).scalar_one_or_none()
        if basis is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                "回复依据不存在",
                status_code=404,
            )
        # 重放必须先于可变的发送状态：消息已被接受后，连接降级或联系人被 block
        # 都不能把同一 client_message_id 的重放翻成 409（否则客户端会无限重试）。
        recipient = conversation.external_chat_id or ""
        digest = _intent_hash(
            client_message_id=client_message_id,
            conversation_id=conversation_id,
            recipient=recipient,
            text=text,
            business_basis_id=business_basis_id,
        )
        existing = _existing_intent(
            session,
            tenant_id,
            member_id,
            client_message_id,
            digest,
        )
        if existing is not None:
            return message_view(existing), False

        if not conversation.external_chat_id:
            raise ServiceError(
                STATE_CONFLICT,
                "会话尚未建立外部收件人",
                status_code=409,
            )
        if connection is None or connection.status != "active":
            raise ServiceError(
                STATE_CONFLICT,
                "连接当前不可发送",
                status_code=409,
            )
        if contact is None or contact.suppressed or contact.erased_at is not None:
            raise ServiceError(
                STATE_CONFLICT,
                "联系人已停止接收消息",
                status_code=409,
            )

        message_id = str(uuid4())
        quota_reserve(
            session,
            tenant_id=tenant_id,
            operation_id=message_id,
            settings=settings,
            now=now,
        )
        conversation.last_message_seq += 1
        conversation.last_message_at = now
        message = Message(
            tenant_id=tenant_id,
            id=message_id,
            conversation_id=conversation.id,
            connection_id=conversation.connection_id,
            seq=conversation.last_message_seq,
            direction="outbound",
            kind="text",
            body=text,
            status="queued",
            client_message_id=client_message_id,
            purpose="service",
            initiator_type="member",
            initiator_id=member_id,
            business_basis_type="inbound_reply",
            business_basis_id=business_basis_id,
            policy_version=POLICY_VERSION,
            recipient_snapshot_ciphertext=encrypt_recipient_snapshot(
                recipient,
                context=snapshot_context("recipient", message_id),
                settings=settings,
            ),
            intent_hash=digest,
            dispatch_generation=0,
            occurred_at=now,
        )
        session.add(message)
        session.flush()
        # 外发意图与依据校验已通过；文本入队同一事务记录关键词，worker 重试不另生成命中。
        from app.modules.keywords.service import record_message_keyword_hits

        record_message_keyword_hits(session, message)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _existing_intent(
                session,
                tenant_id,
                member_id,
                client_message_id,
                digest,
            )
            if existing is None:
                raise ServiceError(
                    STATE_CONFLICT,
                    "发送意图状态冲突",
                    status_code=409,
                ) from exc
            return message_view(existing), False
        return message_view(message), True


def _media_intent_hash(
    *,
    client_message_id: str,
    conversation_id: str,
    recipient: str,
    file_id: str,
    caption: str | None,
    business_basis_id: str,
) -> str:
    canonical = json.dumps(
        {
            "client_message_id": client_message_id,
            "conversation_id": conversation_id,
            "recipient": recipient,
            "kind": "media",
            "purpose": "service",
            "business_basis_type": "inbound_reply",
            "business_basis_id": business_basis_id,
            "file_id": file_id,
            # 省略与显式 null 等价：都表示无 caption。
            "caption": caption or "",
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _effective_send_media(provider: ProviderConfig | None) -> str:
    if provider is None:
        return "unverified"
    capabilities = dict(provider.capabilities or {})
    capabilities.setdefault("send_media", "unverified")
    return capabilities.get("send_media", "unverified")


def enqueue_media_message(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    settings: Settings,
    client_message_id: str,
    file_id: str,
    caption: str | None = None,
    business_basis_id: str,
) -> tuple[dict[str, Any], bool]:
    """持久化一条 media 外发意图；重放优先于能力/文件复检。

    校验顺序（合同冻结）：会话 404 → 依据 404 → 外部收件人 409 → 连接 409 →
    联系人 409 → **幂等重放** → 能力 409 → 文件 404 → 用途 422 → 非 ready 409
    → MIME 422 → 超限 422 → 额度 409 → 入队。
    """

    now = _now()
    with db.session() as session:
        conversation = session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if conversation is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                _CONVERSATION_NOT_FOUND,
                status_code=404,
            )
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == conversation.connection_id,
            )
        ).scalar_one_or_none()
        contact = session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id == conversation.contact_id,
            )
        ).scalar_one_or_none()
        basis = session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == conversation_id,
                Message.id == business_basis_id,
                Message.direction == "inbound",
                Message.kind == "text",
                Message.external_message_id.is_not(None),
            )
        ).scalar_one_or_none()
        if basis is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                "回复依据不存在",
                status_code=404,
            )
        recipient = conversation.external_chat_id or ""
        digest = _media_intent_hash(
            client_message_id=client_message_id,
            conversation_id=conversation_id,
            recipient=recipient,
            file_id=file_id,
            caption=caption,
            business_basis_id=business_basis_id,
        )
        # 幂等重放必须最先返回：能力回退或 file 状态变化不能把已接受的消息翻成 409。
        existing = _existing_intent(
            session,
            tenant_id,
            member_id,
            client_message_id,
            digest,
        )
        if existing is not None:
            return message_view(existing), False

        # 以下三条是「能不能发」，不是「是不是你发的」：必须在重放之后，
        # 否则联系人被 block / 连接掉线会把已接受消息的重放翻成 409。
        if not conversation.external_chat_id:
            raise ServiceError(
                STATE_CONFLICT,
                "会话尚未建立外部收件人",
                status_code=409,
            )
        if connection is None or connection.status != "active":
            raise ServiceError(
                STATE_CONFLICT,
                "连接当前不可发送",
                status_code=409,
            )
        if contact is None or contact.suppressed or contact.erased_at is not None:
            raise ServiceError(
                STATE_CONFLICT,
                "联系人已停止接收消息",
                status_code=409,
            )

        provider = session.get(
            ProviderConfig,
            (tenant_id, connection.provider_config_id),
        )
        send_media = _effective_send_media(provider)
        if send_media != "supported":
            raise ServiceError(
                PROVIDER_CAPABILITY_UNSUPPORTED,
                (
                    "渠道不支持媒体发送"
                    if send_media == "unsupported"
                    else "渠道媒体能力未验证"
                ),
                status_code=409,
            )

        file_row = session.get(FileRecord, (tenant_id, file_id))
        if file_row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "文件不存在", status_code=404)
        if file_row.purpose != "message_attachment":
            raise ServiceError(
                VALIDATION_FAILED,
                "该文件用途不能用于消息媒体",
                status_code=422,
            )
        if file_row.status != "ready":
            raise ServiceError(
                MEDIA_FILE_NOT_READY,
                "文件尚未就绪",
                status_code=409,
            )
        if file_row.detected_mime not in MESSAGE_ATTACHMENT_MIMES:
            raise ServiceError(
                MEDIA_TYPE_UNSUPPORTED,
                "文件类型不支持媒体发送",
                status_code=422,
            )
        if file_row.size_bytes > settings.file_upload_max_bytes:
            raise ServiceError(
                MEDIA_TOO_LARGE,
                "文件超过媒体发送上限",
                status_code=422,
            )

        message_id = str(uuid4())
        quota_reserve(
            session,
            tenant_id=tenant_id,
            operation_id=message_id,
            settings=settings,
            now=now,
        )
        conversation.last_message_seq += 1
        conversation.last_message_at = now
        message = Message(
            tenant_id=tenant_id,
            id=message_id,
            conversation_id=conversation.id,
            connection_id=conversation.connection_id,
            seq=conversation.last_message_seq,
            direction="outbound",
            kind="media",
            body=None,
            caption=caption,
            file_id=file_id,
            status="queued",
            client_message_id=client_message_id,
            purpose="service",
            initiator_type="member",
            initiator_id=member_id,
            business_basis_type="inbound_reply",
            business_basis_id=business_basis_id,
            policy_version=POLICY_VERSION,
            recipient_snapshot_ciphertext=encrypt_recipient_snapshot(
                recipient,
                context=snapshot_context("recipient", message_id),
                settings=settings,
            ),
            intent_hash=digest,
            dispatch_generation=0,
            occurred_at=now,
        )
        session.add(message)
        session.flush()
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _existing_intent(
                session,
                tenant_id,
                member_id,
                client_message_id,
                digest,
            )
            if existing is None:
                raise ServiceError(
                    STATE_CONFLICT,
                    "发送意图状态冲突",
                    status_code=409,
                ) from exc
            return message_view(existing), False
        return message_view(message), True


def _canonical_variables(variables: dict[str, str]) -> str:
    return json.dumps(
        variables,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _effective_send_template(provider: ProviderConfig | None) -> str:
    if provider is None:
        return "unverified"
    capabilities = dict(provider.capabilities or {})
    return capabilities.get("send_template", "unverified")


def _template_intent_hash(
    *,
    client_message_id: str,
    conversation_id: str,
    connection_id: str,
    recipient: str,
    message_template_id: str,
    template_version: int,
    locale: str,
    variables_hash: str,
    purpose: str,
    business_basis_type: str,
    business_basis_id: str,
) -> str:
    canonical = json.dumps(
        {
            "client_message_id": client_message_id,
            "conversation_id": conversation_id,
            "connection_id": connection_id,
            "recipient": recipient,
            "kind": "template",
            "purpose": purpose,
            "business_basis_type": business_basis_type,
            "business_basis_id": business_basis_id,
            "message_template_id": message_template_id,
            "template_version": template_version,
            "locale": locale,
            "variables_hash": variables_hash,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _send_v1_declaration(template: MessageTemplate) -> dict[str, object]:
    """只认受控 send_v1；历史 arbitrary body_schema 不构成可信发送声明。"""

    def reject() -> ServiceError:
        return ServiceError(
            TEMPLATE_NOT_SENDABLE,
            "消息模板缺少可信发送声明",
            status_code=422,
        )

    if not template.external_id:
        raise reject()
    schema = template.body_schema if isinstance(template.body_schema, dict) else {}
    declaration = schema.get("send_v1")
    if not isinstance(declaration, dict):
        raise reject()
    category = declaration.get("category")
    parameters = declaration.get("parameters")
    if (
        category not in _TEMPLATE_CATEGORY_PURPOSE
        or declaration.get("component") != "body_text"
        or not isinstance(parameters, list)
    ):
        raise reject()
    normalized: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in parameters:
        if not isinstance(item, dict):
            raise reject()
        key = item.get("key")
        required = item.get("required")
        if (
            not isinstance(key, str)
            or not 1 <= len(key) <= 80
            or type(required) is not bool
        ):
            raise reject()
        if key in seen:
            raise reject()
        seen.add(key)
        normalized.append({"key": key, "required": required})
    return {"category": category, "parameters": normalized}


def _validate_template_variables(
    parameters: list[dict[str, object]],
    variables: dict[str, str],
) -> None:
    declared = {str(item["key"]) for item in parameters}
    required = {str(item["key"]) for item in parameters if item["required"] is True}
    given = set(variables)
    if not required <= given or not given <= declared:
        raise ServiceError(
            VALIDATION_FAILED,
            "变量绑定必须与模板发送声明一致",
            status_code=422,
        )


def _template_inbound_basis(
    session: Session,
    tenant_id: str,
    conversation_id: str,
    connection_id: str,
    basis_id: str,
) -> Message:
    basis = session.execute(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
            Message.connection_id == connection_id,
            Message.id == basis_id,
            Message.direction == "inbound",
            Message.kind == "text",
            Message.external_message_id.is_not(None),
        )
    ).scalar_one_or_none()
    if basis is None:
        raise ServiceError(RESOURCE_NOT_FOUND, "回复依据不存在", status_code=404)
    return basis


def _template_marketing_basis(
    session: Session,
    tenant_id: str,
    conversation: Conversation,
    basis_id: str,
) -> ConsentEvent:
    consent = session.execute(
        select(ConsentEvent).where(
            ConsentEvent.tenant_id == tenant_id,
            ConsentEvent.id == basis_id,
        )
    ).scalar_one_or_none()
    if (
        consent is None
        or consent.contact_id != conversation.contact_id
        or consent.channel != "whatsapp"
        or consent.purpose != "marketing"
    ):
        # 相同 ID 跨租户/联系人/渠道/用途一律按不可见处理（P0 §2）
        raise ServiceError(RESOURCE_NOT_FOUND, "营销同意依据不存在", status_code=404)
    return consent


def _latest_marketing_grant(
    session: Session,
    *,
    tenant_id: str,
    contact_id: str,
) -> ConsentEvent | None:
    return session.execute(
        select(ConsentEvent)
        .where(
            ConsentEvent.tenant_id == tenant_id,
            ConsentEvent.contact_id == contact_id,
            ConsentEvent.channel == "whatsapp",
            ConsentEvent.purpose == "marketing",
            # 写入口允许提前至多 5 分钟落事件；未生效事件不能当当前 grant。
            ConsentEvent.occurred_at <= _now(),
        )
        .order_by(ConsentEvent.occurred_at.desc(), ConsentEvent.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _template_existing_message(
    session: Session,
    tenant_id: str,
    member_id: str,
    client_message_id: str,
) -> Message | None:
    return session.execute(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.initiator_type == "member",
            Message.initiator_id == member_id,
            Message.client_message_id == client_message_id,
        )
    ).scalar_one_or_none()


def _template_replay_matches(
    existing: Message,
    *,
    conversation_id: str,
    purpose: str,
    template_id: str,
    locale: str,
    variables_hash: str,
    basis_type: str,
    basis_id: str,
) -> bool:
    return (
        existing.kind == "template"
        and existing.conversation_id == conversation_id
        and existing.purpose == purpose
        and existing.message_template_id == template_id
        and existing.locale == locale
        and existing.variables_hash == variables_hash
        and existing.business_basis_type == basis_type
        and existing.business_basis_id == basis_id
    )


def enqueue_template_message(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    settings: Settings,
    client_message_id: str,
    message_template_id: str,
    locale: str,
    variables: dict[str, str],
    purpose: str,
    business_basis_type: str,
    business_basis_id: str,
) -> tuple[dict[str, Any], bool]:
    """持久化一条模板外发意图；顺序按 P0 冻结稿 §3，重放先于可变发送状态。"""

    now = _now()
    variables_hash = hashlib.sha256(
        _canonical_variables(variables).encode()
    ).hexdigest()
    with db.session() as session:
        conversation = session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if conversation is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                _CONVERSATION_NOT_FOUND,
                status_code=404,
            )

        # 1) 依据可见性/归属（含 ID 跨租户/联系人/渠道/用途），不看它当前是否仍有效。
        basis_message: Message | None = None
        if business_basis_type == "inbound_reply":
            basis_message = _template_inbound_basis(
                session,
                tenant_id,
                conversation.id,
                conversation.connection_id,
                business_basis_id,
            )
        else:
            _template_marketing_basis(
                session, tenant_id, conversation, business_basis_id
            )

        # 2) 幂等重放：按请求字段与持久快照比较，模板换版/审批撤回/能力降级
        # 都不能把已接受的意图翻成 409 或新发送。
        existing = _template_existing_message(
            session, tenant_id, member_id, client_message_id
        )
        if existing is not None:
            if _template_replay_matches(
                existing,
                conversation_id=conversation_id,
                purpose=purpose,
                template_id=message_template_id,
                locale=locale,
                variables_hash=variables_hash,
                basis_type=business_basis_type,
                basis_id=business_basis_id,
            ):
                return message_view(existing), False
            raise ServiceError(
                STATE_CONFLICT,
                "client_message_id 已用于不同发送内容",
                status_code=409,
            )

        # 3) 新意图：可变发送状态与能力闸先于模板/同意有效性。
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == conversation.connection_id,
            )
        ).scalar_one_or_none()
        contact = session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id == conversation.contact_id,
            )
        ).scalar_one_or_none()
        recipient = conversation.external_chat_id or ""
        if not conversation.external_chat_id:
            raise ServiceError(
                STATE_CONFLICT,
                "会话尚未建立外部收件人",
                status_code=409,
            )
        if connection is None or connection.status != "active":
            raise ServiceError(
                STATE_CONFLICT,
                "连接当前不可发送",
                status_code=409,
            )
        # 模板路径只按决策时点的生效撤回判定；共享 `suppressed` 列可能因未来
        # 事件提前置位（保守），不参与模板拒绝。隐私擦除仍由 `erased_at` 硬拒绝。
        if contact is None or contact.erased_at is not None:
            raise ServiceError(
                STATE_CONFLICT,
                "联系人已停止接收消息",
                status_code=409,
            )
        if marketing_withdrawn_at(
            session,
            tenant_id=tenant_id,
            contact_id=contact.id,
            at=now,
        ):
            raise ServiceError(
                STATE_CONFLICT,
                "联系人已停止接收消息",
                status_code=409,
            )

        provider = session.get(
            ProviderConfig,
            (tenant_id, connection.provider_config_id),
        )
        send_template = _effective_send_template(provider)
        if send_template != "supported":
            raise ServiceError(
                PROVIDER_CAPABILITY_UNSUPPORTED,
                (
                    "渠道不支持模板发送"
                    if send_template == "unsupported"
                    else "渠道模板能力未验证"
                ),
                status_code=409,
            )

        template = session.get(MessageTemplate, (tenant_id, message_template_id))
        if template is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "消息模板不存在", status_code=404)
        if template.connection_id != conversation.connection_id:
            raise ServiceError(VALIDATION_FAILED, "模板不属于该连接", status_code=422)
        if template.approval != "approved":
            raise ServiceError(
                TEMPLATE_NOT_APPROVED, "消息模板未获上游批准", status_code=422
            )
        declaration = _send_v1_declaration(template)
        if _TEMPLATE_CATEGORY_PURPOSE[str(declaration["category"])] != purpose:
            raise ServiceError(
                VALIDATION_FAILED, "模板类别与发送用途不匹配", status_code=422
            )
        if template.locale != locale:
            raise ServiceError(VALIDATION_FAILED, "模板语言不匹配", status_code=422)
        _validate_template_variables(
            declaration["parameters"],  # type: ignore[arg-type]
            variables,
        )

        if basis_message is not None:
            occurred_at = basis_message.occurred_at
            if occurred_at > now or now >= occurred_at + _service_window(settings):
                raise ServiceError(
                    SERVICE_WINDOW_CLOSED, "服务窗口已关闭", status_code=409
                )
        else:
            grant = _latest_marketing_grant(
                session,
                tenant_id=tenant_id,
                contact_id=conversation.contact_id,
            )
            if (
                grant is None
                or grant.action != "grant"
                or grant.id != business_basis_id
            ):
                raise ServiceError(
                    CONSENT_MISSING, "营销同意缺失或已撤回", status_code=409
                )

        digest = _template_intent_hash(
            client_message_id=client_message_id,
            conversation_id=conversation_id,
            connection_id=conversation.connection_id,
            recipient=recipient,
            message_template_id=message_template_id,
            template_version=template.template_version,
            locale=template.locale,
            variables_hash=variables_hash,
            purpose=purpose,
            business_basis_type=business_basis_type,
            business_basis_id=business_basis_id,
        )
        message_id = str(uuid4())
        conversation.last_message_seq += 1
        conversation.last_message_at = now
        message = Message(
            tenant_id=tenant_id,
            id=message_id,
            conversation_id=conversation.id,
            connection_id=conversation.connection_id,
            seq=conversation.last_message_seq,
            direction="outbound",
            kind="template",
            body=None,
            purpose=purpose,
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
            business_basis_type=business_basis_type,
            business_basis_id=business_basis_id,
            policy_version=POLICY_VERSION,
            recipient_snapshot_ciphertext=encrypt_recipient_snapshot(
                recipient,
                context=snapshot_context("recipient", message_id),
                settings=settings,
            ),
            intent_hash=digest,
            dispatch_generation=0,
            occurred_at=now,
        )
        session.add(message)
        session.flush()
        # 模板发送本轮不建额度对象：DEC09 pending，验收断言无 QuotaReservation。
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _template_existing_message(
                session, tenant_id, member_id, client_message_id
            )
            if existing is not None and _template_replay_matches(
                existing,
                conversation_id=conversation_id,
                purpose=purpose,
                template_id=message_template_id,
                locale=locale,
                variables_hash=variables_hash,
                basis_type=business_basis_type,
                basis_id=business_basis_id,
            ):
                return message_view(existing), False
            raise ServiceError(
                STATE_CONFLICT,
                "发送意图状态冲突",
                status_code=409,
            ) from exc
        return message_view(message), True


def has_queued_outbound() -> bool:
    with db.session() as session:
        return (
            session.execute(
                select(Message.id)
                .where(
                    Message.direction == "outbound",
                    Message.status == "queued",
                    (
                        Message.next_attempt_at.is_(None)
                        | (Message.next_attempt_at <= _now())
                    ),
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )


def _reservation_release(
    session: Session,
    *,
    tenant_id: str,
    message_id: str,
    target: str,
) -> None:
    """按消息终态结算预留；unknown 只转对账、绝不释放额度。"""

    if target == "consumed":
        quota_commit(session, tenant_id=tenant_id, operation_id=message_id)
    elif target == "released":
        quota_rollback(session, tenant_id=tenant_id, operation_id=message_id)
    elif target == "reconciliation_required":
        quota_mark_reconciliation_required(
            session,
            tenant_id=tenant_id,
            operation_id=message_id,
        )
    else:
        raise ValueError(f"unsupported quota settlement target: {target!r}")


def _campaign_media_claim_denial(
    session: Session,
    *,
    message: Message,
    tenant: Tenant | None,
    membership: Membership | None,
    conversation: Conversation | None,
    connection: BusinessConnection | None,
    contact: Contact | None,
    provider: ProviderConfig | None,
    settings: Settings,
) -> tuple[tuple[str, str] | None, dict[str, Any] | None]:
    """F11.01-C：campaign 媒体出网前复检。

    先走 F11.01-B campaign 的活动/同意/联系人/号码门（不满足记 cancelled 或保持
    queued），再校验 send_media 与文件（不满足记 failed）；绝不降级成 text/template，
    也不在未外发时标 accepted。
    """

    now = _now()

    def deny(status: str, code: str) -> tuple[tuple[str, str], None]:
        return (status, code), None

    if message.purpose != "marketing" or message.initiator_type != "member":
        return deny("failed", "unsupported_send_intent")
    if not message.file_id:
        return deny("failed", "media_file_unavailable")
    if tenant is None or tenant.status != "active":
        return deny("cancelled", "tenant_not_active")
    if (
        membership is None
        or membership.status != "active"
        or "messages.send" not in permissions(session, message.tenant_id, membership.id)
    ):
        return deny("cancelled", "sender_permission_revoked")
    if conversation is None:
        return deny("cancelled", "conversation_not_found")
    if connection is None or connection.status != "active":
        return deny("cancelled", "connection_not_active")
    campaign = session.get(Campaign, (message.tenant_id, message.business_basis_id))
    if campaign is None:
        return deny("cancelled", "business_basis_invalid")
    if campaign.status == "paused":
        return ("keep_queued", "campaign_paused"), None
    if campaign.status in {"cancelled", "failed"}:
        code = (
            "campaign_cancelled" if campaign.status == "cancelled" else "campaign_failed"
        )
        return deny("cancelled", code)
    if campaign.status != "running":
        return ("keep_queued", "campaign_not_running"), None
    if contact is None or contact.erased_at is not None or contact.suppressed:
        return deny("cancelled", "contact_suppressed")
    if not contact.phone_e164:
        return deny("cancelled", "recipient_missing")
    latest_consent = session.execute(
        select(ConsentEvent.id, ConsentEvent.action)
        .where(
            ConsentEvent.tenant_id == message.tenant_id,
            ConsentEvent.contact_id == conversation.contact_id,
            ConsentEvent.channel == "whatsapp",
            ConsentEvent.purpose == "marketing",
            ConsentEvent.occurred_at <= now,
        )
        .order_by(ConsentEvent.occurred_at.desc(), ConsentEvent.id.desc())
        .limit(1)
    ).first()
    if latest_consent is None or latest_consent.action != "grant":
        return deny("cancelled", "consent_missing")
    if _effective_send_media(provider) != "supported":
        return deny("failed", "provider_capability_unsupported")
    file_row = session.get(FileRecord, (message.tenant_id, message.file_id))
    if (
        file_row is None
        or file_row.purpose != "message_attachment"
        or file_row.status != "ready"
        or file_row.detected_mime not in MESSAGE_ATTACHMENT_MIMES
        or file_row.size_bytes > settings.file_upload_max_bytes
    ):
        return deny("failed", "media_file_unavailable")
    return None, {"consent_event_id": latest_consent.id}


def _deny_claim(
    session: Session,
    *,
    message: Message,
    attempt_number: int,
    reason_code: str,
    target: str = "cancelled",
) -> None:
    membership = (
        session.get(Membership, (message.tenant_id, message.initiator_id))
        if message.initiator_id
        else None
    )
    session.add(
        MessagePolicyCheck(
            tenant_id=message.tenant_id,
            message_id=message.id,
            attempt_number=attempt_number,
            checked_at=_now(),
            initiator_authz_version=membership.authz_version if membership else 0,
            policy_version=message.policy_version or POLICY_VERSION,
            business_basis_id=message.business_basis_id or str(uuid4()),
            consent_event_id=None,
            decision="deny",
            reason_code=reason_code,
        )
    )
    message.status = target
    message.error_code = reason_code
    message.version += 1
    _reservation_release(
        session,
        tenant_id=message.tenant_id,
        message_id=message.id,
        target="released",
    )


def _template_claim_denial(
    session: Session,
    *,
    message: Message,
    tenant: Tenant | None,
    membership: Membership | None,
    conversation: Conversation | None,
    connection: BusinessConnection | None,
    contact: Contact | None,
    basis: Message | None,
    provider: ProviderConfig | None,
    settings: Settings,
) -> tuple[tuple[str, str] | None, dict[str, Any] | None]:
    """Worker 出网前复检（P0 §5 最终四条）。

    前置条件不满足记 cancelled；模板自身问题记 failed；两种情况都不调 provider，
    模板消息没有额度预留，释放路径为空操作。
    """

    now = _now()

    def deny(status: str, code: str) -> tuple[tuple[str, str], None]:
        return (status, code), None

    if (
        message.purpose not in {"service", "marketing"}
        or message.initiator_type != "member"
    ):
        return deny("failed", "unsupported_send_intent")
    if not (
        message.message_template_id
        and message.template_version is not None
        and message.locale
        and message.variables_json
        and message.variables_hash
    ):
        return deny("failed", "template_unavailable")
    if tenant is None or tenant.status != "active":
        return deny("cancelled", "tenant_not_active")
    if (
        membership is None
        or membership.status != "active"
        or "messages.send"
        not in permissions(session, message.tenant_id, membership.id)
    ):
        return deny("cancelled", "sender_permission_revoked")
    if conversation is None:
        return deny("cancelled", "conversation_not_found")
    if connection is None or connection.status != "active":
        return deny("cancelled", "connection_not_active")
    campaign: Campaign | None = None
    if message.business_basis_type == "campaign_dispatch":
        # F11.01-B：campaign 消息按活动状态与最新同意事件判定；paused 保持 queued。
        campaign = session.get(Campaign, (message.tenant_id, message.business_basis_id))
        if campaign is None:
            return deny("cancelled", "business_basis_invalid")
        if campaign.status == "paused":
            return ("keep_queued", "campaign_paused"), None
        if campaign.status in {"cancelled", "failed"}:
            code = "campaign_cancelled" if campaign.status == "cancelled" else "campaign_failed"
            return deny("cancelled", code)
        if campaign.status != "running":
            return ("keep_queued", "campaign_not_running"), None
    # 模板路径只按决策时点的生效撤回判定；共享 `suppressed` 列不参与模板拒绝。
    if contact is None or contact.erased_at is not None:
        return deny("cancelled", "contact_suppressed")
    if campaign is not None and contact.suppressed:
        return deny("cancelled", "contact_suppressed")
    # campaign basis 的同意判定在下方 basis 分支统一做（词表要求 consent_missing）。
    if message.business_basis_type != "campaign_dispatch" and marketing_withdrawn_at(
        session,
        tenant_id=message.tenant_id,
        contact_id=contact.id,
        at=now,
    ):
        return deny("cancelled", "contact_suppressed")
    if not conversation.external_chat_id and campaign is None:
        return deny("cancelled", "recipient_missing")
    # campaign 发送的 provider recipient 只能是 phone_e164（不用 external_chat_id），
    # 缺失时在解密快照之前就判死，避免空/占位收件人进入发送。
    if campaign is not None and not contact.phone_e164:
        return deny("cancelled", "recipient_missing")

    consent_event_id: str | None = None
    if message.business_basis_type == "inbound_reply":
        if basis is None or basis.connection_id != message.connection_id:
            return deny("cancelled", "business_basis_invalid")
        occurred_at = basis.occurred_at
        if occurred_at > now or now >= occurred_at + _service_window(settings):
            return deny("cancelled", "service_window_closed")
    elif message.business_basis_type == "marketing_consent":
        grant = _latest_marketing_grant(
            session,
            tenant_id=message.tenant_id,
            contact_id=conversation.contact_id,
        )
        if (
            grant is None
            or grant.action != "grant"
            or grant.id != message.business_basis_id
        ):
            return deny("cancelled", "consent_missing")
        consent_event_id = grant.id
    elif message.business_basis_type == "campaign_dispatch":
        latest_consent = session.execute(
            select(ConsentEvent.id, ConsentEvent.action)
            .where(
                ConsentEvent.tenant_id == message.tenant_id,
                ConsentEvent.contact_id == conversation.contact_id,
                ConsentEvent.channel == "whatsapp",
                ConsentEvent.purpose == "marketing",
                ConsentEvent.occurred_at <= now,
            )
            .order_by(ConsentEvent.occurred_at.desc(), ConsentEvent.id.desc())
            .limit(1)
        ).first()
        if latest_consent is None or latest_consent.action != "grant":
            return deny("cancelled", "consent_missing")
        consent_event_id = latest_consent.id
    else:
        return deny("cancelled", "business_basis_invalid")

    if _effective_send_template(provider) != "supported":
        return deny("failed", "provider_capability_unsupported")

    template = session.get(
        MessageTemplate,
        (message.tenant_id, message.message_template_id),
    )
    if template is None or template.connection_id != message.connection_id:
        return deny("failed", "template_unavailable")
    if template.approval != "approved":
        return deny("failed", "template_not_approved")
    try:
        snapshot = decrypt_template_snapshot(
            str(message.variables_json),
            context=snapshot_context("template", message.id),
            settings=settings,
        )
        declaration = _send_v1_declaration(template)
    except (MessageSecretError, ServiceError):
        return deny("failed", "template_version_changed")
    variables = snapshot.get("variables")
    template_meta = snapshot.get("template")
    if not isinstance(variables, dict) or not isinstance(template_meta, dict):
        return deny("failed", "template_variables_invalid")
    expected_hash = hashlib.sha256(
        _canonical_variables(
            {str(key): str(value) for key, value in variables.items()}
        ).encode()
    ).hexdigest()
    if expected_hash != message.variables_hash:
        return deny("failed", "template_variables_invalid")
    if (
        template.template_version != message.template_version
        or template.locale != message.locale
        or template.external_id != template_meta.get("external_id")
        or template.name != template_meta.get("name")
        or declaration["category"] != template_meta.get("category")
        or declaration["parameters"] != template_meta.get("parameters")
    ):
        return deny("failed", "template_version_changed")
    parameters = declaration["parameters"]
    if not isinstance(parameters, list):
        return deny("failed", "template_version_changed")
    declared = {item["key"] for item in parameters}
    required = {
        item["key"] for item in parameters if item["required"] is True
    }
    given = set(variables)
    if not required <= given or not given <= declared:
        return deny("failed", "template_variables_invalid")

    ordered: list[tuple[str, str]] = []
    for item in parameters:
        key = str(item["key"])
        if key not in variables:
            continue
        value = variables[key]
        if not isinstance(value, str):
            return deny("failed", "template_variables_invalid")
        ordered.append((key, value))
    return None, {
        "external_id": str(template.external_id),
        "name": template.name,
        "locale": template.locale,
        "parameters": ordered,
        "consent_event_id": consent_event_id,
    }


def _claim_next(    settings: Settings,
) -> tuple[bool, OutboundClaim | None]:
    now = _now()
    with db.session() as session:
        message = session.execute(
            select(Message)
            .where(
                Message.direction == "outbound",
                Message.status == "queued",
                (
                    Message.next_attempt_at.is_(None)
                    | (Message.next_attempt_at <= now)
                ),
                # F11.01-B：paused/scheduled 活动的 campaign 消息在领取查询直接排除，
                # 避免「领到再 keep_queued」的空转；cancelled/failed 仍可领，以便判死。
                ~exists(
                    select(Campaign.id).where(
                        Campaign.tenant_id == Message.tenant_id,
                        Campaign.id == Message.business_basis_id,
                        Message.business_basis_type == "campaign_dispatch",
                        Campaign.status.in_(("paused", "scheduled")),
                    )
                ),
            )
            .order_by(Message.occurred_at, Message.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if message is None:
            return False, None

        attempt_number = message.dispatch_generation + 1
        membership = (
            session.get(Membership, (message.tenant_id, message.initiator_id))
            if message.initiator_id
            else None
        )
        tenant = session.get(Tenant, message.tenant_id)
        conversation = _conversation_row(
            session,
            message.tenant_id,
            message.conversation_id,
        )
        connection = (
            session.get(
                BusinessConnection,
                (message.tenant_id, message.connection_id),
            )
            if conversation
            else None
        )
        contact = (
            session.get(Contact, (message.tenant_id, conversation.contact_id))
            if conversation
            else None
        )
        basis = (
            session.execute(
                select(Message).where(
                    Message.tenant_id == message.tenant_id,
                    Message.conversation_id == message.conversation_id,
                    Message.id == message.business_basis_id,
                    Message.direction == "inbound",
                    Message.kind == "text",
                    Message.external_message_id.is_not(None),
                )
            ).scalar_one_or_none()
            if message.business_basis_id
            else None
        )

        provider = (
            session.get(
                ProviderConfig,
                (message.tenant_id, connection.provider_config_id),
            )
            if connection
            else None
        )
        template_payload: dict[str, Any] | None = None
        media_payload: dict[str, Any] | None = None
        if message.kind == "media" and message.business_basis_type == "campaign_dispatch":
            # F11.01-C：campaign 媒体单独一条门，不走 service 消息的通用分支。
            media_denial, media_payload = _campaign_media_claim_denial(
                session,
                message=message,
                tenant=tenant,
                membership=membership,
                conversation=conversation,
                connection=connection,
                contact=contact,
                provider=provider,
                settings=settings,
            )
            if media_denial is not None:
                status, reason_code = media_denial
                if status == "keep_queued":
                    session.rollback()
                    return False, None
                _deny_claim(
                    session,
                    message=message,
                    attempt_number=attempt_number,
                    reason_code=reason_code,
                    target=status,
                )
                session.commit()
                return True, None
        if message.kind == "template":
            denial, template_payload = _template_claim_denial(
                session,
                message=message,
                tenant=tenant,
                membership=membership,
                conversation=conversation,
                connection=connection,
                contact=contact,
                basis=basis,
                provider=provider,
                settings=settings,
            )
            if denial is not None:
                status, reason_code = denial
                if status == "keep_queued":
                    # 活动不在 running：本轮没有可出网的消息，返回 False 让上层退避，
                    # 不能返回 True（否则调用方不 sleep，形成紧循环）。
                    session.rollback()
                    return False, None
                _deny_claim(
                    session,
                    message=message,
                    attempt_number=attempt_number,
                    reason_code=reason_code,
                    target=status,
                )
                session.commit()
                return True, None
        if message.kind != "template" and not (
            message.kind == "media"
            and message.business_basis_type == "campaign_dispatch"
        ):
            deny_reason: str | None = None
            if (
                message.purpose != "service"
                or message.kind not in {"text", "media"}
                or (message.kind == "media" and not message.file_id)
                or message.initiator_type != "member"
            ):
                deny_reason = "unsupported_send_intent"
            elif tenant is None or tenant.status != "active":
                deny_reason = "tenant_not_active"
            elif (
                membership is None
                or membership.status != "active"
                or "messages.send"
                not in permissions(session, message.tenant_id, membership.id)
            ):
                deny_reason = "sender_permission_revoked"
            elif conversation is None:
                deny_reason = "conversation_not_found"
            elif connection is None or connection.status != "active":
                deny_reason = "connection_not_active"
            elif (
                contact is None
                or contact.suppressed
                or contact.erased_at is not None
            ):
                deny_reason = "contact_suppressed"
            elif basis is None:
                deny_reason = "business_basis_invalid"
            elif not conversation.external_chat_id:
                deny_reason = "recipient_missing"

            if deny_reason is not None:
                _deny_claim(
                    session,
                    message=message,
                    attempt_number=attempt_number,
                    reason_code=deny_reason,
                )
                session.commit()
                return True, None

        assert membership is not None
        assert connection is not None
        assert conversation is not None
        # campaign 派发允许无外部会话：recipient 取物化时的收件人快照（phone）。
        assert (
            conversation.external_chat_id is not None
            or message.business_basis_type == "campaign_dispatch"
        )
        try:
            recipient = decrypt_recipient_snapshot(
                message.recipient_snapshot_ciphertext or "",
                context=snapshot_context("recipient", message.id),
                settings=settings,
            )
        except MessageSecretError:
            message.status = "failed"
            message.error_code = "recipient_snapshot_invalid"
            message.version += 1
            session.add(
                MessagePolicyCheck(
                    tenant_id=message.tenant_id,
                    message_id=message.id,
                    attempt_number=attempt_number,
                    checked_at=now,
                    initiator_authz_version=membership.authz_version,
                    policy_version=message.policy_version or POLICY_VERSION,
                    business_basis_id=message.business_basis_id,
                    consent_event_id=None,
                    decision="deny",
                    reason_code="recipient_snapshot_invalid",
                )
            )
            _reservation_release(
                session,
                tenant_id=message.tenant_id,
                message_id=message.id,
                target="released",
            )
            session.commit()
            return True, None

        message.status = "submitting"
        message.dispatch_generation = attempt_number
        message.next_attempt_at = None
        message.version += 1
        session.add(
            MessagePolicyCheck(
                tenant_id=message.tenant_id,
                message_id=message.id,
                attempt_number=attempt_number,
                checked_at=now,
                initiator_authz_version=membership.authz_version,
                policy_version=message.policy_version or POLICY_VERSION,
                business_basis_id=message.business_basis_id,
                consent_event_id=(
                    template_payload["consent_event_id"]
                    if template_payload
                    else (
                        media_payload["consent_event_id"]
                        if media_payload
                        else None
                    )
                ),
                decision="allow",
                reason_code="allowed",
            )
        )
        attempt = DeliveryAttempt(
            tenant_id=message.tenant_id,
            message_id=message.id,
            attempt=attempt_number,
            dispatch_generation=attempt_number,
            outcome=None,
            rejection_retryable=False,
            started_at=now,
        )
        session.add(attempt)
        session.flush()
        claim = OutboundClaim(
            tenant_id=message.tenant_id,
            message_id=message.id,
            attempt_id=attempt.id,
            generation=attempt_number,
            instance=connection.external_business_id or "",
            recipient=recipient,
            text=message.body or "",
            kind=message.kind,
            file_id=message.file_id,
            caption=message.caption,
            template=(
                ProviderTemplateSend(
                    external_id=str(template_payload["external_id"]),
                    name=str(template_payload["name"]),
                    locale=str(template_payload["locale"]),
                    parameters=tuple(template_payload["parameters"]),
                )
                if template_payload
                else None
            ),
        )
        session.commit()
        return True, claim


def _finish_claim(
    claim: OutboundClaim,
    *,
    state: str,
    external_message_id: str | None,
    error_code: str | None,
) -> None:
    now = _now()
    with db.session() as session:
        message = session.execute(
            select(Message)
            .where(
                Message.tenant_id == claim.tenant_id,
                Message.id == claim.message_id,
            )
            .with_for_update()
        ).scalar_one()
        attempt = session.execute(
            select(DeliveryAttempt)
            .where(
                DeliveryAttempt.tenant_id == claim.tenant_id,
                DeliveryAttempt.id == claim.attempt_id,
            )
            .with_for_update()
        ).scalar_one()
        generation_is_current = (
            message.status == "submitting"
            and message.dispatch_generation == claim.generation
        )
        if not generation_is_current:
            session.commit()
            return
        if external_message_id is not None and message.external_message_id is None:
            message.external_message_id = external_message_id
            session.flush()
        if state == "accepted":
            message.status = "accepted"
        else:
            message.status = state
        message.error_code = error_code
        message.version += 1
        attempt.outcome = {
            "accepted": "accepted",
            "failed": "rejected",
            "unknown": "unknown",
        }[state]
        attempt.external_id = external_message_id
        attempt.error_code = error_code
        attempt.finished_at = now
        attempt.version += 1
        reservation_target = {
            "accepted": "consumed",
            "failed": "released",
            "unknown": "reconciliation_required",
        }[state]
        _reservation_release(
            session,
            tenant_id=claim.tenant_id,
            message_id=claim.message_id,
            target=reservation_target,
        )
        if external_message_id is not None:
            match_unmatched_receipts(
                session,
                tenant_id=claim.tenant_id,
                connection_id=message.connection_id,
                external_message_id=external_message_id,
            )
        session.commit()


def _load_media(claim: OutboundClaim, settings: Settings) -> ProviderMediaSend:
    """按 tenant 复检 File 并从隔离区读字节；不可用时抛 ``_MediaUnavailable``。"""

    if not claim.file_id:
        raise _MediaUnavailable
    with db.session() as session:
        file_row = session.execute(
            select(FileRecord).where(
                FileRecord.tenant_id == claim.tenant_id,
                FileRecord.id == claim.file_id,
            )
        ).scalar_one_or_none()
        if (
            file_row is None
            or file_row.purpose != "message_attachment"
            or file_row.status != "ready"
            or file_row.detected_mime not in MESSAGE_ATTACHMENT_MIMES
            or file_row.size_bytes > settings.file_upload_max_bytes
        ):
            raise _MediaUnavailable
        storage_key = file_row.storage_key
        filename = file_row.filename
        mime = file_row.detected_mime
    try:
        with LocalPrivateStorage(settings.files_private_dir).open_quarantine(
            storage_key
        ) as handle:
            content = handle.read(settings.file_upload_max_bytes + 1)
    except (OSError, StorageSecurityError):
        raise _MediaUnavailable from None
    if not content or len(content) > settings.file_upload_max_bytes:
        raise _MediaUnavailable
    assert mime is not None
    return ProviderMediaSend(
        content=content,
        filename=filename,
        mime=mime,
        media_type="image" if mime.startswith("image/") else "document",
        caption=claim.caption,
    )


def process_next_outbound(
    *,
    settings: Settings,
    adapter: ProviderAdapter,
) -> bool:
    processed, claim = _claim_next(settings)
    if not processed:
        return False
    if claim is None:
        return True
    try:
        if claim.kind == "template":
            template = claim.template
            if template is None:
                _finish_claim(
                    claim,
                    state="failed",
                    external_message_id=None,
                    error_code="template_unavailable",
                )
                return True
            result = adapter.send_template(claim.instance, claim.recipient, template)
            if not result.external_message_id:
                _finish_claim(
                    claim,
                    state="unknown",
                    external_message_id=None,
                    error_code="template_delivery_unknown",
                )
                return True
        elif claim.kind == "media":
            result = adapter.send_media(
                claim.instance,
                claim.recipient,
                _load_media(claim, settings),
            )
        else:
            result = adapter.send_text(claim.instance, claim.recipient, claim.text)
    except _MediaUnavailable:
        _finish_claim(
            claim,
            state="failed",
            external_message_id=None,
            error_code="media_file_unavailable",
        )
        return True
    except ProviderError as exc:
        definite_rejection = bool(
            exc.http_status
            and 400 <= exc.http_status < 500
            and exc.http_status != 408
        )
        template_error = claim.kind == "template"
        _finish_claim(
            claim,
            state="failed" if definite_rejection else "unknown",
            external_message_id=None,
            error_code=(
                (
                    "template_provider_rejected"
                    if definite_rejection
                    else "template_delivery_unknown"
                )
                if template_error
                else exc.code
            ),
        )
        return True
    except Exception:
        _finish_claim(
            claim,
            state="unknown",
            external_message_id=None,
            error_code=(
                "template_delivery_unknown"
                if claim.kind == "template"
                else "worker_provider_exception"
            ),
        )
        return True
    _finish_claim(
        claim,
        state="accepted",
        external_message_id=result.external_message_id,
        error_code=None,
    )
    return True
