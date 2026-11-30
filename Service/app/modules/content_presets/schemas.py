"""F11.01 local content preset DTOs."""

import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

_SAFE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


def validate_variable_keys(keys: list[str]) -> list[str]:
    if len(keys) > 20:
        raise ValueError("variable_keys supports at most 20 entries")
    if len(set(keys)) != len(keys):
        raise ValueError("variable_keys must be unique")
    if any(not _SAFE_KEY.fullmatch(key) for key in keys):
        raise ValueError("variable_keys contains an invalid key")
    return keys


class ContentPresetCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=4096)
    locale: str = Field(min_length=1, max_length=16)
    variable_keys: list[str] = Field(default_factory=list)
    media_file_id: UUID | None = None

    @model_validator(mode="after")
    def keys_are_valid(self) -> "ContentPresetCreateRequest":
        validate_variable_keys(self.variable_keys)
        # F11.01-C：带媒体时正文是 caption，上限收紧到 1024。
        if self.media_file_id is not None and len(self.body) > 1024:
            raise ValueError("带媒体的正文最多 1024 字符")
        return self


class ContentPresetPatchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        # 与 require_change 的「至少一项」等价；空对象运行时仍是 422。
        json_schema_extra={"minProperties": 1},
    )

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra={"not": {"type": "null"}},
    )
    body: str | None = Field(
        default=None,
        min_length=1,
        max_length=4096,
        json_schema_extra={"not": {"type": "null"}},
    )
    locale: str | None = Field(
        default=None,
        min_length=1,
        max_length=16,
        json_schema_extra={"not": {"type": "null"}},
    )
    variable_keys: list[str] | None = Field(
        default=None,
        json_schema_extra={"not": {"type": "null"}},
    )
    # F11.01-C：省略=不变、null=清除、UUID=设置（唯一允许显式 null 的 PATCH 字段）。
    media_file_id: UUID | None = None

    @model_validator(mode="after")
    def require_change(self) -> "ContentPresetPatchRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("name", "body", "locale", "variable_keys"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.variable_keys is not None:
            validate_variable_keys(self.variable_keys)
        return self


class ContentPresetView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    body: str
    locale: str
    variable_keys: list[str]
    media_file_id: UUID | None
    version: int = Field(ge=1)
    enabled: bool
    provider_approved: Literal[False] = False
