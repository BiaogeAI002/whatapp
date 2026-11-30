"""API05 request/response DTOs frozen before implementation."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectionStatus(StrEnum):
    pending_authorization = "pending_authorization"
    verifying = "verifying"
    active = "active"
    degraded = "degraded"
    disabled = "disabled"
    revoked = "revoked"
    error = "error"
    archived = "archived"


class CapabilityStatus(StrEnum):
    supported = "supported"
    unsupported = "unsupported"
    unverified = "unverified"


class ProviderConfigView(BaseModel):
    id: UUID
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["evolution"]
    enabled: bool
    secret_configured: bool
    capabilities: dict[str, CapabilityStatus]


class CreateProviderConfigRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["evolution"]


class RemoteDeleteState(StrEnum):
    not_requested = "not_requested"
    unsupported = "unsupported"
    pending = "pending"
    reclaimed = "reclaimed"
    unknown = "unknown"
    rejected = "rejected"


class RemoteDeleteView(BaseModel):
    """派生视图：能力 + 该连接最近一条 connection_remote_delete Job。"""

    state: RemoteDeleteState
    capability: CapabilityStatus
    job_id: UUID | None
    attempted_at: datetime | None
    finished_at: datetime | None
    error_code: (
        Literal[
            "EXTERNAL_RESULT_UNKNOWN",
            "PROVIDER_REJECTED",
            "PROVIDER_CAPABILITY_UNSUPPORTED",
            "INITIATOR_PERMISSION_REVOKED",
            "CONNECTION_VERSION_CHANGED",
            "CONNECTION_NOT_REVOKED",
            "CONNECTION_NOT_FOUND",
        ]
        | None
    ) = None


class ConnectionView(BaseModel):
    id: UUID
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["evolution"]
    provider_config_id: UUID
    organization_ids: list[UUID]
    phone_e164: str | None
    status: ConnectionStatus
    note: str | None = Field(default=None, max_length=500)
    authorized_at: datetime | None
    last_checked_at: datetime | None
    last_error_code: str | None
    version: int = Field(ge=1)
    remote_delete: RemoteDeleteView


class CreateConnectionRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=80)
    provider_config_id: UUID


class PatchConnectionRequest(StrictRequest):
    model_config = ConfigDict(
        extra="forbid",
        # 与 require_a_change 的「至少一项」等价；空对象运行时仍是 422。
        json_schema_extra={"minProperties": 1},
    )

    name: str | None = Field(default=None, min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_a_change(self) -> "PatchConnectionRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        return self


class OnboardingIntentView(BaseModel):
    intent_id: UUID
    connection_id: UUID
    status: Literal["pending_authorization", "verifying", "active", "error"]
    qr_code: str | None
    expires_at: datetime


class CreateConnectionAssignmentRequest(StrictRequest):
    organization_id: UUID
    actions: list[str] = Field(min_length=1)


class ConnectionAssignmentView(BaseModel):
    id: UUID
    connection_id: UUID
    organization_id: UUID
    actions: list[str]
    version: int = Field(ge=1)


class ConnectionEventView(BaseModel):
    id: UUID
    occurred_at: datetime
    from_state: ConnectionStatus | None
    to_state: ConnectionStatus
    reason_code: str = Field(min_length=1, max_length=80)


class ConnectionCapabilities(RootModel[dict[str, CapabilityStatus]]):
    pass


class WebhookAck(BaseModel):
    ok: Literal[True] = True
