"""F11.01-A campaign draft and validation DTOs."""

import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

_SAFE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


class VariableBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=120)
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
    model_config = ConfigDict(extra="forbid")

    tags: list[str] = Field(default_factory=list, max_length=20)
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


class CampaignPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=80)
    connection_id: UUID | None = None
    message_template_id: UUID | None = None
    locale: str | None = Field(default=None, min_length=1, max_length=16)
    variable_bindings: dict[str, VariableBinding] | None = None
    recipient_filter: RecipientFilter | None = None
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


class CampaignView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    connection_id: UUID
    message_template_id: UUID
    name: str
    locale: str
    variable_bindings: dict[str, VariableBinding]
    recipient_filter: RecipientFilter
    content_preset_id: UUID | None
    content_preset_version: int | None
    content_preset_snapshot: CampaignContentPresetSnapshotView | None
    config_hash: str
    status: str
    version: int = Field(ge=1)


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
    errors: list[dict[str, Any]]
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
