"""F21.01-A audit query response DTO."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

AuditActorType = Literal["member", "api_key", "system"]
AuditResult = Literal["success", "failure"]


class AuditLogView(BaseModel):
    id: UUID
    created_at: datetime
    actor_type: AuditActorType
    actor_id: UUID
    action: str
    resource_type: str
    resource_id: UUID | None
    result: AuditResult
    trace_id: str
    redacted_diff: dict[str, Any] | None


class PlatformAuditLogView(BaseModel):
    id: UUID
    created_at: datetime
    actor_type: Literal["platform_member", "system"]
    actor_id: UUID | None
    action: str
    target_tenant_id: UUID | None
    resource_type: str
    resource_id: UUID | None
    result: AuditResult
    trace_id: str
    redacted_metadata: dict[str, Any]
