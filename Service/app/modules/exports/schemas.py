"""Strict F10.01-C export and F20.01-B ticket DTOs."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ImportErrorField = Literal[
    "row_number",
    "disposition",
    "error_codes",
    "phone_masked",
    "display_name",
    "variables",
]
IMPORT_ERROR_FIELDS: tuple[ImportErrorField, ...] = (
    "row_number",
    "disposition",
    "error_codes",
    "phone_masked",
    "display_name",
    "variables",
)


class ImportErrorsFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    import_id: UUID


class CreateExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset: Literal["import_errors"]
    filters: ImportErrorsFilters
    fields: list[ImportErrorField] = Field(
        default_factory=lambda: list(IMPORT_ERROR_FIELDS),
        min_length=1,
    )

    @field_validator("fields")
    @classmethod
    def canonicalize_fields(
        cls,
        value: list[ImportErrorField],
    ) -> list[ImportErrorField]:
        selected = set(value)
        return [
            field
            for field in IMPORT_ERROR_FIELDS
            if field in selected
        ]


class ExportView(BaseModel):
    id: UUID
    dataset: Literal["import_errors"]
    status: Literal["pending", "running", "retrying", "succeeded", "failed"]
    file_id: UUID | None
    expires_at: str
    created_at: str
    version: int = Field(ge=1)


class DownloadTicketView(BaseModel):
    ticket_url: str
    expires_at: str
