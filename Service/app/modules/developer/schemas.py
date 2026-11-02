"""T05-A API key request/response DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiKeyResourceScope(StrictRequest):
    connection_ids: list[UUID] = Field(min_length=1, max_length=100)

    @field_validator("connection_ids")
    @classmethod
    def ids_must_be_unique(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("connection_ids must be unique")
        return value


class CreateApiKeyRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[str] = Field(min_length=1, max_length=16)
    resource_scope: ApiKeyResourceScope
    expires_at: datetime | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("scopes")
    @classmethod
    def scopes_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("scopes must be unique")
        return value


class ApiKeyView(BaseModel):
    id: UUID
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    status: Literal["active", "revoked", "expired"]
    version: int = Field(ge=1)


class ApiKeyIssueView(BaseModel):
    key: ApiKeyView
    secret: str | None
    secret_available: bool


class CreateApiTestRequest(StrictRequest):
    connection_id: UUID
    scenario: Literal["read_connection"]
