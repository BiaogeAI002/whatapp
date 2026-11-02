"""F10-A contact and consent DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ContactView(BaseModel):
    id: UUID
    phone: str | None
    phone_masked: str | None
    display_name: str | None
    tags: list[str]
    source: str
    suppressed: bool
    version: int = Field(ge=1)


class CreateContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone: str = Field(min_length=1, max_length=32)
    default_region: str | None = Field(default=None, min_length=2, max_length=2)
    display_name: str | None = Field(default=None, max_length=80)
    source: str = Field(min_length=1, max_length=80)
    tags: list[str] = Field(default_factory=list, max_length=20)


class PatchContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    display_name: str | None = Field(default=None, max_length=80)
    tags: list[str] | None = Field(default=None, max_length=20)


class ConsentEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: str = Field(min_length=1, max_length=32)
    purpose: Literal["service", "marketing"]
    action: Literal["grant", "withdraw"]
    source: str = Field(min_length=1, max_length=100)
    evidence_ref: str = Field(min_length=1, max_length=255)
    policy_version: str = Field(min_length=1, max_length=40)
    occurred_at: datetime


class OptOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: str = Field(min_length=1, max_length=32)
    reason: str = Field(min_length=1, max_length=255)


class ConsentEventView(BaseModel):
    id: UUID
    contact_id: UUID
    channel: str
    purpose: Literal["service", "marketing"]
    action: Literal["grant", "withdraw"]
    source: str
    evidence_ref: str
    policy_version: str
    occurred_at: datetime
