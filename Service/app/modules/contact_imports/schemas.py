"""F10.01A strict manual import request and response DTOs."""

import re
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

_VARIABLE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_RESERVED_VARIABLES = {"phone", "display_name", "whatsapp_number"}
_MAPPING_VARIABLES = {"first_name", "last_name", "other"}


def _physical_column_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("column name must be a string")
    normalized = value.strip()
    if not normalized:
        raise ValueError("column name must not be blank")
    if any(ord(character) < 32 or ord(character) == 127 for character in normalized):
        raise ValueError("column name must not contain control characters")
    return normalized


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


class ImportMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone: str = Field(min_length=1, max_length=80)
    display_name: str | None = Field(default=None, max_length=80)
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    other: str | None = Field(default=None, max_length=80)
    custom: dict[str, str] = Field(default_factory=dict)

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_required_column(cls, value: str) -> str:
        return _physical_column_name(value)

    @field_validator(
        "display_name",
        "first_name",
        "last_name",
        "other",
        mode="before",
    )
    @classmethod
    def normalize_optional_column(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return _physical_column_name(str(value))

    @field_validator("custom")
    @classmethod
    def validate_custom_columns(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 20:
            raise ValueError("custom mapping allows at most 20 entries")
        normalized: dict[str, str] = {}
        for key, column in value.items():
            if key in _RESERVED_VARIABLES or key in _MAPPING_VARIABLES:
                raise ValueError(f"variable key {key} is reserved")
            if _VARIABLE_KEY.fullmatch(key) is None:
                raise ValueError(f"variable key {key} is invalid")
            column = _physical_column_name(column)
            if len(column) > 80:
                raise ValueError(f"column for {key} must be 1-80 characters")
            normalized[key] = column
        return normalized

    @model_validator(mode="after")
    def physical_columns_must_be_unique(self) -> "ImportMapping":
        variable_count = len(self.custom) + sum(
            column is not None
            for column in (self.first_name, self.last_name, self.other)
        )
        if variable_count > 20:
            raise ValueError("mapping allows at most 20 variable columns")
        columns = [
            self.phone,
            self.display_name,
            self.first_name,
            self.last_name,
            self.other,
            *self.custom.values(),
        ]
        present = [column for column in columns if column is not None]
        normalized = [column.casefold() for column in present]
        if len(normalized) != len(set(normalized)):
            raise ValueError("a physical column may be mapped only once")
        return self


class CreateFileImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: UUID
    mapping: ImportMapping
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
    source_kind: Literal["manual", "csv", "xls", "xlsx"]
    file_id: UUID | None = None
    mapping: ImportMapping | None = None
    mapping_hash: str | None = None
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

    @field_serializer("mapping")
    def compact_mapping(self, value: ImportMapping | None) -> dict[str, Any] | None:
        return value.model_dump(mode="json", exclude_none=True) if value else None


class ContactImportFileColumns(BaseModel):
    file_id: UUID
    columns: list[str]
    suggested_mapping: ImportMapping | None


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
