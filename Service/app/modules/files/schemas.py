"""F20.01-A strict private upload DTOs."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_UPLOAD_MIMES = frozenset(
    {
        "text/csv",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
)


class UploadIntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    filename: str = Field(min_length=1, max_length=255)
    mime: str = Field(min_length=1, max_length=100)
    size_bytes: int = Field(gt=0)
    purpose: Literal["contact_import"]

    @field_validator("filename")
    @classmethod
    def filename_is_display_name_only(cls, value: str) -> str:
        if "/" in value or "\\" in value or "\x00" in value:
            raise ValueError("filename must be a display name without path segments")
        return value

    @field_validator("mime")
    @classmethod
    def normalize_mime(cls, value: str) -> str:
        return value.lower()


class UploadIntentView(BaseModel):
    file_id: UUID
    upload_url: str
    expires_at: str
    version: int = Field(ge=1)
