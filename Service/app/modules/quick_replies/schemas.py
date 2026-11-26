"""F07.02 quick reply request and response DTOs."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class QuickReplyView(BaseModel):
    id: UUID
    organization_id: UUID | None
    title: str
    category: str | None
    body: str
    enabled: bool
    version: int = Field(ge=1)


class CreateQuickReplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=80)
    category: str | None = Field(default=None, max_length=40)
    body: str = Field(min_length=1, max_length=4096)
    enabled: bool = True
    organization_id: UUID | None = None


class PatchQuickReplyRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        # 与 require_change 的「至少一项」等价；空对象运行时仍是 422。
        json_schema_extra={"minProperties": 1},
    )

    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra={"not": {"type": "null"}},
    )
    category: str | None = Field(default=None, max_length=40)
    body: str | None = Field(
        default=None,
        min_length=1,
        max_length=4096,
        json_schema_extra={"not": {"type": "null"}},
    )
    enabled: bool | None = Field(default=None, json_schema_extra={"not": {"type": "null"}})

    @model_validator(mode="after")
    def require_change(self) -> "PatchQuickReplyRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("title", "body", "enabled"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self
