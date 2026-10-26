"""F10.01A strict manual import request and response DTOs."""

import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_VARIABLE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_RESERVED_VARIABLES = {"phone", "display_name", "whatsapp_number"}


class ManualImportRowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone: str = Field(min_length=1, max_length=32)
    display_name: str | None = Field(default=None, max_length=80)
    variables: dict[str, str] = Field(default_factory=dict)

    @field_validator("variables")
    @classmethod
    def validate_variables(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 20:
            raise ValueError("variables allows at most 20 entries")
        normalized: dict[str, str] = {}
        for key, item in value.items():
            if key in _RESERVED_VARIABLES:
                raise ValueError(f"variable key {key} is reserved")
            if _VARIABLE_KEY.fullmatch(key) is None:
                raise ValueError(f"variable key {key} is invalid")
            if len(item) > 500:
                raise ValueError(f"variable value for {key} is too long")
            normalized[key] = item
        return normalized


class CreateManualImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[ManualImportRowRequest] = Field(min_length=1, max_length=1000)
    default_region: str | None = Field(default=None, min_length=2, max_length=2)

    @field_validator("default_region")
    @classmethod
    def normalize_region(cls, value: str | None) -> str | None:
        return value.upper() if value else None


class ImportCounts(BaseModel):
    total: int = Field(ge=0)
    valid: int = Field(ge=0)
    error: int = Field(ge=0)
    duplicate: int = Field(ge=0)
    conflict: int = Field(ge=0)


class ContactImportView(BaseModel):
    id: UUID
    source_kind: Literal["manual"]
    status: Literal[
        "validating",
        "ready",
        "processing",
        "completed",
        "failed",
        "cancelled",
    ]
    counts: ImportCounts
    default_region: str | None
    source_hash: str
    config_hash: str
    validation_job_id: UUID | None
    processing_job_id: UUID | None
    confirmed_by: UUID | None
    created_at: str
    version: int = Field(ge=1)


class ContactImportRowView(BaseModel):
    id: UUID
    row_number: int = Field(ge=1)
    normalized_contact_ref: str | None
    phone: str | None
    phone_masked: str | None
    display_name: str | None
    variables: dict[str, str]
    disposition: Literal["valid", "error", "duplicate", "conflict"]
    selected: bool
    error_codes: list[str]
    contact_id: UUID | None


class RowResolutionChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    normalized_contact_ref: str = Field(pattern=r"^[0-9a-f]{64}$")
    row_id: UUID


class ResolveContactImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choices: list[RowResolutionChoice] = Field(min_length=1, max_length=1000)


class ConfirmContactImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    config_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
