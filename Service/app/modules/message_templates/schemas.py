"""F11.01-A message template DTOs."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

TemplateApproval = Literal["unverified", "pending", "approved", "rejected", "disabled"]


class MessageTemplateView(BaseModel):
    id: UUID
    connection_id: UUID
    name: str
    locale: str
    template_version: int = Field(ge=1)
    approval: TemplateApproval
    body_schema: dict[str, Any]
    version: int = Field(ge=1)


class SyncMessageTemplatesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: UUID
