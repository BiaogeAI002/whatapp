"""F09 keyword API DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

KeywordMode = Literal["exact", "contains"]


class KeywordRuleView(BaseModel):
    id: UUID
    phrase: str
    mode: KeywordMode
    enabled: bool
    rule_version: int = Field(ge=1)
    version: int = Field(ge=1)


class CreateKeywordRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phrase: str = Field(min_length=1, max_length=200)
    mode: KeywordMode
    enabled: bool = True


class PatchKeywordRuleRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        # 与 require_change 的「至少一项」等价；空对象运行时仍是 422。
        json_schema_extra={"minProperties": 1},
    )

    phrase: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        json_schema_extra={"not": {"type": "null"}},
    )
    mode: KeywordMode | None = Field(default=None, json_schema_extra={"not": {"type": "null"}})
    enabled: bool | None = Field(default=None, json_schema_extra={"not": {"type": "null"}})

    @model_validator(mode="after")
    def require_change(self) -> "PatchKeywordRuleRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("phrase", "mode", "enabled"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class KeywordHitView(BaseModel):
    id: UUID
    rule_id: UUID
    rule_version: int = Field(ge=1)
    message_id: UUID
    conversation_id: UUID
    hit_seq: int = Field(ge=1)
    matched_at: datetime
    body_preview: str | None = Field(default=None, max_length=160)


class KeywordScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["range", "gap_fill"]
    from_at: datetime
    to_at: datetime

    @model_validator(mode="after")
    def valid_window(self) -> "KeywordScanRequest":
        if self.to_at <= self.from_at:
            raise ValueError("to_at must be later than from_at")
        return self


class KeywordScanView(BaseModel):
    id: UUID
    job_id: UUID
    mode: Literal["range", "gap_fill"]
    status: Literal["pending", "running", "retrying", "succeeded", "failed", "cancelled"]
    from_at: datetime
    to_at: datetime
    processed: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    error_code: str | None = None
    last_success_watermark: datetime | None
    created_at: datetime


class KeywordMonitorSummary(BaseModel):
    rule_count: int = Field(ge=0)
    enabled_count: int = Field(ge=0)
    hit_count: int = Field(ge=0)
    new_count: int = Field(ge=0)
    baseline_seq: int = Field(ge=0)
    latest_hit_seq: int = Field(ge=0)
    last_scan: KeywordScanView | None = None


class KeywordBaselineView(BaseModel):
    baseline_seq: int = Field(ge=0)
    version: int = Field(ge=1)
