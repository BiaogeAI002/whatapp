"""Strict bounded export and download-ticket DTOs."""

from typing import Annotated, Literal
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


class ImportErrorsExportRequest(BaseModel):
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


ContactExportField = Literal[
    "contact_id",
    "phone",
    "phone_masked",
    "display_name",
    "tags",
    "source",
    "suppressed",
    "version",
    "created_at",
]
CONTACT_EXPORT_FIELDS: tuple[ContactExportField, ...] = (
    "contact_id",
    "phone",
    "phone_masked",
    "display_name",
    "tags",
    "source",
    "suppressed",
    "version",
    "created_at",
)


class ContactsExportFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tag: str | None = Field(default=None, min_length=1, max_length=40)
    source: str | None = Field(default=None, min_length=1, max_length=100)
    suppressed: bool | None = None


class ContactsExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset: Literal["contacts"]
    filters: ContactsExportFilters = Field(default_factory=ContactsExportFilters)
    include_full_phone: bool = False
    fields: list[ContactExportField] = Field(
        default_factory=lambda: list(CONTACT_EXPORT_FIELDS),
        min_length=1,
    )

    @field_validator("fields")
    @classmethod
    def canonicalize_fields(
        cls,
        value: list[ContactExportField],
    ) -> list[ContactExportField]:
        selected = set(value)
        return [
            field
            for field in CONTACT_EXPORT_FIELDS
            if field in selected
        ]


CreateExportRequest = Annotated[
    ImportErrorsExportRequest | ContactsExportRequest,
    Field(discriminator="dataset"),
]
ExportDataset = Literal["import_errors", "contacts", "privacy_contact"]


class ExportView(BaseModel):
    id: UUID
    dataset: ExportDataset
    # 取消只终结生成 Job，导出资源仍可查询且不会获得下载资格。
    status: Literal["pending", "running", "retrying", "succeeded", "failed", "cancelled"]
    file_id: UUID | None
    expires_at: str
    created_at: str
    version: int = Field(ge=1)


class DownloadTicketView(BaseModel):
    ticket_url: str
    expires_at: str
