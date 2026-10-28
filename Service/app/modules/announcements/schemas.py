"""F20.03-A announcement request and response DTOs."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AnnouncementOrganizationView(BaseModel):
    id: UUID
    name: str
    enabled: bool


class AnnouncementView(BaseModel):
    id: UUID
    title: str
    body: str
    published: bool
    expires_at: str | None
    organizations: list[AnnouncementOrganizationView]
    version: int = Field(ge=1)


class CreateAnnouncementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=20_000)
    organization_ids: list[UUID] = Field(min_length=1, max_length=100)
    expires_at: datetime | None = None


class PatchAnnouncementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=120)
    body: str | None = Field(default=None, min_length=1, max_length=20_000)
    organization_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    expires_at: datetime | None = None
    published: bool | None = None

    @model_validator(mode="after")
    def require_change(self) -> "PatchAnnouncementRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("title", "body", "organization_ids", "published"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self
