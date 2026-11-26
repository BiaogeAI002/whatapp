"""F06.01 会话与消息请求/响应 DTO。"""

import json
import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationView(BaseModel):
    id: UUID
    connection_id: UUID
    contact_id: UUID
    contact_display_name: str | None = Field(default=None, max_length=80)
    phone_masked: str | None = Field(default=None, max_length=32)
    external_chat_id: str | None = Field(default=None, max_length=255)
    last_message_at: datetime | None
    last_inbound_at: datetime | None
    unread_count: int = Field(ge=0)
    archived: bool
    starred: bool
    assigned_membership_id: UUID | None
    version: int = Field(ge=1)


class ApiConversationView(BaseModel):
    """K 只读会话视图：不包含成员未读和负责人等 M 专属状态。"""

    id: UUID
    connection_id: UUID
    contact_id: UUID
    contact_display_name: str | None = Field(default=None, max_length=80)
    phone_masked: str | None = Field(default=None, max_length=32)
    last_message_at: datetime | None
    last_inbound_at: datetime | None
    archived: bool
    starred: bool
    version: int = Field(ge=1)


class CreateConversationRequest(StrictRequest):
    connection_id: UUID
    contact_id: UUID


class PatchConversationRequest(StrictRequest):
    model_config = ConfigDict(
        extra="forbid",
        # 与 require_a_change 的「至少一项」等价；空对象运行时仍是 422。
        json_schema_extra={"minProperties": 1},
    )

    archived: bool | None = None
    starred: bool | None = None

    @model_validator(mode="after")
    def require_a_change(self) -> "PatchConversationRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        return self


class AssignConversationRequest(StrictRequest):
    membership_id: UUID


class MarkConversationReadRequest(StrictRequest):
    last_message_id: UUID


class MessageAttachmentView(BaseModel):
    status: Literal[
        "pending_fetch",
        "fetching",
        "retrying",
        "scanning",
        "ready",
        "rejected",
        "failed",
    ]
    media_type: Literal["image", "document"]
    filename: str | None = Field(default=None, max_length=255)
    mime: str | None = Field(default=None, max_length=100)
    size_bytes: int | None = Field(default=None, ge=1)
    downloadable: bool
    error_code: str | None = Field(default=None, max_length=80)


class MessageView(BaseModel):
    id: UUID
    conversation_id: UUID
    connection_id: UUID
    direction: Literal["inbound", "outbound"]
    kind: Literal["text", "media", "template"]
    body: str | None = Field(default=None, max_length=4096)
    caption: str | None = Field(default=None, max_length=1024)
    file_id: UUID | None
    external_message_id: str | None = Field(default=None, max_length=255)
    # F06.02C：M 视图只给模板身份，不给变量值；非模板消息保持 null。
    message_template_id: UUID | None = None
    template_version: int | None = Field(default=None, ge=1)
    locale: str | None = Field(default=None, max_length=16)
    occurred_at: datetime
    status: str | None = Field(default=None, max_length=40)
    error_code: str | None = Field(default=None, max_length=80)
    version: int = Field(ge=1)
    reconciliation_required: bool = False
    attachment: MessageAttachmentView | None = None


class ApiMessageView(BaseModel):
    """K 只读消息视图：正文可读，不返回供应商标识与媒体内部引用。"""

    id: UUID
    conversation_id: UUID
    connection_id: UUID
    direction: Literal["inbound", "outbound"]
    kind: Literal["text", "media", "template"]
    body: str | None = Field(default=None, max_length=4096)
    occurred_at: datetime
    status: str | None = Field(default=None, max_length=40)
    version: int = Field(ge=1)


class InboundReplyBasis(StrictRequest):
    type: Literal["inbound_reply"]
    id: UUID


class MarketingConsentBasis(StrictRequest):
    type: Literal["marketing_consent"]
    id: UUID


_MAX_TEMPLATE_VARIABLES = 32
_MAX_TEMPLATE_KEY = 80
_MAX_TEMPLATE_VALUE = 1024
_MAX_TEMPLATE_PAYLOAD_BYTES = 16 * 1024


class SendTemplateMessageRequest(StrictRequest):
    """P0 冻结稿 §1：七字段全部必填；purpose 与依据类型必须配对。"""

    client_message_id: UUID
    kind: Literal["template"]
    message_template_id: UUID
    locale: str = Field(min_length=1, max_length=16)
    variables: dict[str, str]
    purpose: Literal["service", "marketing"]
    business_basis: Annotated[
        InboundReplyBasis | MarketingConsentBasis,
        Field(discriminator="type"),
    ]

    @field_validator("locale")
    @classmethod
    def locale_must_match_exactly(cls, value: str) -> str:
        if not value.strip() or value != value.strip():
            raise ValueError("locale must not be blank or padded")
        return value

    @field_validator("variables")
    @classmethod
    def variables_must_stay_in_bounds(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > _MAX_TEMPLATE_VARIABLES:
            raise ValueError("too many template variables")
        for key, item in value.items():
            if not 1 <= len(key) <= _MAX_TEMPLATE_KEY:
                raise ValueError("template variable key length out of bounds")
            if not isinstance(item, str) or not item.strip():
                raise ValueError("template variable value must not be blank")
            if len(item) > _MAX_TEMPLATE_VALUE:
                raise ValueError("template variable value length out of bounds")
        canonical = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if len(canonical.encode("utf-8")) > _MAX_TEMPLATE_PAYLOAD_BYTES:
            raise ValueError("template variables payload too large")
        return value

    @model_validator(mode="after")
    def basis_must_match_purpose(self) -> "SendTemplateMessageRequest":
        expected = (
            "inbound_reply" if self.purpose == "service" else "marketing_consent"
        )
        if self.business_basis.type != expected:
            raise ValueError("business_basis type does not match purpose")
        return self


class SendTextMessageRequest(StrictRequest):
    client_message_id: UUID
    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=4096)
    purpose: Literal["service"]
    business_basis: InboundReplyBasis

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value


class SendMediaMessageRequest(StrictRequest):
    client_message_id: UUID
    kind: Literal["media"]
    file_id: UUID
    caption: str | None = Field(default=None, min_length=1, max_length=1024)
    purpose: Literal["service"]
    business_basis: InboundReplyBasis

    @field_validator("caption")
    @classmethod
    def caption_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("caption must not be blank")
        return value


SendMessageRequest = Annotated[
    SendTextMessageRequest | SendMediaMessageRequest | SendTemplateMessageRequest,
    Field(discriminator="kind"),
]


class ReplyBasisView(BaseModel):
    type: Literal["inbound_reply"]
    id: UUID
    body_preview: str = Field(max_length=160)
    occurred_at: datetime


class TemplateBasisView(BaseModel):
    """F06.02C：模板可发时的最小依据；不含证据文本、号码或同意来源。"""

    type: Literal["inbound_reply", "marketing_consent"]
    id: UUID
    expires_at: datetime | None = None


class ReplyBasesView(BaseModel):
    conversation_id: UUID
    connection_ready: bool
    allowed_purposes: list[Literal["service"]]
    bases: list[ReplyBasisView]
    template_bases: list[TemplateBasisView] | None = None


class ManualMessageReconciliationRequest(StrictRequest):
    target_status: Literal["accepted", "delivered", "read", "failed"]
    evidence_kind: Literal["provider_export", "support_ticket"]
    evidence_ref: str = Field(min_length=1, max_length=255)
    observed_at: datetime

    @field_validator("evidence_ref")
    @classmethod
    def evidence_ref_must_be_safe(cls, value: str) -> str:
        value = value.strip()
        if "://" in value:
            raise ValueError("evidence_ref must be an opaque reference, not a URL")
        if not re.fullmatch(r"[A-Za-z0-9._:/=-]{1,255}", value):
            raise ValueError("evidence_ref contains unsupported characters")
        return value

    @field_validator("observed_at")
    @classmethod
    def observed_at_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include timezone")
        return value


class MessageReconciliationView(BaseModel):
    id: UUID
    target_status: Literal["accepted", "delivered", "read", "failed"]
    evidence_kind: Literal["provider_export", "support_ticket"]
    evidence_ref: str = Field(min_length=1, max_length=255)
    observed_at: datetime
    version: int = Field(ge=1)


class MessageReconciliationResult(BaseModel):
    message: MessageView
    reconciliation: MessageReconciliationView
