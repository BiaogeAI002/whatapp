"""F11.01-A campaign draft and validation DTOs."""

import re
from datetime import datetime
from typing import Annotated, Any, Literal, NotRequired, TypedDict
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

_SAFE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
# 与 validate_source 的接受集合逐字对应；只写入 JSON Schema，不在 DTO 层重复校验。
_SOURCE_PATTERN = (
    r"^(recipient\.display_name|recipient\.phone_masked|"
    r"recipient\.variables\.[a-z][a-z0-9_]{0,31})$"
)
# 运行时按 strip 后 1–40 字符校验标签；这里只发布声明，错误码仍由服务层产生。
_Tag = Annotated[str, Field(json_schema_extra={"minLength": 1, "maxLength": 40})]

# 与 docs/architecture/STATES.md 的 SM06 及 chk_campaigns_status 逐字一致；
# F11.01-A 代码当前只写 draft/validating，其余为已冻结的排期/发送状态。
CampaignStatus = Literal[
    "draft",
    "validating",
    "scheduled",
    "running",
    "paused",
    "completed",
    "cancelled",
    "failed",
]

# validation 结果只产生这两种 code；结构见 API-CONTRACT.md 的 F11.01-A 段。
CampaignValidationErrorCode = Literal["CONSENT_MISSING", "VARIABLE_MISSING"]


class VariableBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(
        min_length=1,
        max_length=120,
        json_schema_extra={"pattern": _SOURCE_PATTERN},
    )
    fallback: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_source(self) -> "VariableBinding":
        source = self.source
        if source in {"recipient.display_name", "recipient.phone_masked"}:
            return self
        if source.startswith("recipient.variables."):
            key = source.split(".", 2)[2]
            if _SAFE_KEY.match(key):
                return self
        raise ValueError("variable binding source is not in the allowed set")


class RecipientFilter(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        # 三者不能同时为空：与 require_filter 的“至少一个非空选择器”等价。
        json_schema_extra={
            "not": {
                "properties": {
                    "tags": {"maxItems": 0},
                    "contact_ids": {"maxItems": 0},
                    "import_id": {"type": "null"},
                }
            }
        },
    )

    tags: list[_Tag] = Field(default_factory=list, max_length=20)
    contact_ids: list[UUID] = Field(default_factory=list, max_length=100)
    import_id: UUID | None = None

    @model_validator(mode="after")
    def require_filter(self) -> "RecipientFilter":
        if not self.tags and not self.contact_ids and self.import_id is None:
            raise ValueError("recipient_filter must contain at least one selector")
        return self

    @model_serializer
    def serialize_filters(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self.tags:
            result["tags"] = self.tags
        if self.contact_ids:
            result["contact_ids"] = [str(value) for value in self.contact_ids]
        if self.import_id is not None:
            result["import_id"] = str(self.import_id)
        return result


class RecipientFilterOutput(TypedDict):
    """CampaignView 的受众输出：serializer 只写非空键，三键都可缺省。"""

    tags: NotRequired[list[str]]
    contact_ids: NotRequired[list[str]]
    import_id: NotRequired[str | None]


# 与 require_change 的“预设字段成对变更”同源；只写进 OpenAPI，运行时仍是 422。
# dict[str, list[str]] 因值类型不协变无法直接赋给 json_schema_extra 的 JsonValue，标注为 Any。
_PRESET_PAIR_REQUIRED: dict[str, Any] = {
    "content_preset_id": ["content_preset_version"],
    "content_preset_version": ["content_preset_id"],
}


class CampaignWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    connection_id: UUID
    message_template_id: UUID
    locale: str = Field(min_length=1, max_length=16)
    variable_bindings: dict[str, VariableBinding]
    recipient_filter: RecipientFilter
    content_preset_id: UUID | None = None
    content_preset_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_content_preset_pair(self) -> "CampaignWriteRequest":
        if (self.content_preset_id is None) != (self.content_preset_version is None):
            raise ValueError("content preset id and version must be supplied together")
        return self


class CampaignResumeRequest(BaseModel):
    """F11.02 resume 的请求体：可带新的 scheduled_at，省略则回原状态。"""

    model_config = ConfigDict(extra="forbid")

    scheduled_at: datetime | None = None


class CampaignScheduleRequest(BaseModel):
    """F11.01-B schedule 请求：闭集 {validation_token, scheduled_at}。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    validation_token: str = Field(min_length=1, max_length=4096)
    scheduled_at: datetime


class CampaignPatchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        # 与 require_change 的“至少一项”“预设成对”等价；空对象/单边预设运行时仍是 422。
        json_schema_extra={
            "minProperties": 1,
            "dependentRequired": _PRESET_PAIR_REQUIRED,
        },
    )

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra={"not": {"type": "null"}},
    )
    connection_id: UUID | None = Field(
        default=None, json_schema_extra={"not": {"type": "null"}}
    )
    message_template_id: UUID | None = Field(
        default=None, json_schema_extra={"not": {"type": "null"}}
    )
    locale: str | None = Field(
        default=None,
        min_length=1,
        max_length=16,
        json_schema_extra={"not": {"type": "null"}},
    )
    variable_bindings: dict[str, VariableBinding] | None = Field(
        default=None, json_schema_extra={"not": {"type": "null"}}
    )
    recipient_filter: RecipientFilter | None = Field(
        default=None, json_schema_extra={"not": {"type": "null"}}
    )
    content_preset_id: UUID | None = None
    content_preset_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def require_change(self) -> "CampaignPatchRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in (
            "name",
            "connection_id",
            "message_template_id",
            "locale",
            "variable_bindings",
            "recipient_filter",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        preset_fields = {
            field
            for field in ("content_preset_id", "content_preset_version")
            if field in self.model_fields_set
        }
        if preset_fields and preset_fields != {
            "content_preset_id",
            "content_preset_version",
        }:
            raise ValueError("content preset id and version must be changed together")
        if preset_fields and (self.content_preset_id is None) != (
            self.content_preset_version is None
        ):
            raise ValueError("content preset id and version must both be set or cleared")
        return self


class CampaignContentPresetSnapshotView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    version: int = Field(ge=1)
    name: str
    body: str
    locale: str
    variable_keys: list[str]
    # F11.01-C：恒返键；旧快照/无媒体预设为 null，快照不可变。
    media_file_id: UUID | None


class CampaignView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    connection_id: UUID
    message_template_id: UUID
    name: str
    locale: str
    variable_bindings: dict[str, VariableBinding]
    recipient_filter: RecipientFilterOutput
    content_preset_id: UUID | None
    content_preset_version: int | None
    content_preset_snapshot: CampaignContentPresetSnapshotView | None
    config_hash: str
    status: CampaignStatus
    scheduled_at: datetime | None
    version: int = Field(ge=1)


class CampaignValidationError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: CampaignValidationErrorCode
    contact_id: UUID
    variables: list[str]


class CampaignValidationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    campaign_id: UUID
    campaign_version: int = Field(ge=1)
    config_hash: str
    validation_token: str
    expires_at: datetime
    eligible_count: int = Field(ge=0)
    suppressed_count: int = Field(ge=0)
    errors: list[CampaignValidationError]
    campaign: CampaignView


class CampaignRecipientPreviewView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_id: UUID
    display_name: str
    phone_masked: str
    eligibility: Literal["eligible", "suppressed", "pending"]
    reason_code: str | None
    variables: dict[str, str]
    missing_variables: list[str]
    snapshot_hash: str


# --- F11.03 活动报告（只读派生，形状见 API-CONTRACT.md 的 API11 F11.03 段） ---

# 明细状态 = 资格三值 + 九个投递桶；筛选参数与出参共用同一枚举。
CampaignRecipientReportStatus = Literal[
    "pending",
    "suppressed",
    "queued",
    "submitting",
    "retry_wait",
    "accepted",
    "delivered",
    "read",
    "failed",
    "unknown",
    "cancelled",
]


class CampaignReportCounts(BaseModel):
    """selected = pending + suppressed + 九桶之和；delivered_total 是派生聚合。"""

    selected: int = Field(ge=0)
    eligible: int = Field(ge=0)
    suppressed: int = Field(ge=0)
    pending: int = Field(ge=0)
    queued: int = Field(ge=0)
    submitting: int = Field(ge=0)
    retry_wait: int = Field(ge=0)
    accepted: int = Field(ge=0)
    delivered: int = Field(ge=0)
    delivered_total: int = Field(ge=0)
    read: int = Field(ge=0)
    failed: int = Field(ge=0)
    unknown: int = Field(ge=0)
    cancelled: int = Field(ge=0)


class CampaignReportTimelineEventView(BaseModel):
    job_id: UUID
    kind: Literal["campaign_validate", "campaign_dispatch"]
    # 与 JobView.status（identity/schemas.py）逐字同序：时间线状态即 SM12.job。
    status: Literal["pending", "running", "retrying", "succeeded", "failed", "cancelled"]
    attempt: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime
    error_code: str | None = None


class CampaignReportView(BaseModel):
    campaign_id: UUID
    campaign_status: CampaignStatus
    scheduled_at: datetime | None
    completed: bool
    counts: CampaignReportCounts
    timeline: list[CampaignReportTimelineEventView]
    timeline_truncated: bool


class CampaignRecipientReportView(BaseModel):
    contact_id: UUID
    step: int = Field(ge=1)
    eligibility: Literal["eligible", "suppressed", "pending"]
    status: CampaignRecipientReportStatus
    reason_code: str | None = None
    message_id: UUID | None = None
    occurred_at: datetime | None = None
    status_updated_at: datetime | None = None
