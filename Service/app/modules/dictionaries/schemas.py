"""F20.03-B dictionary request and response DTOs."""

import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DictionaryCategory = Literal[
    "contact_source",
    "service_region",
    "customer_tier",
]
_CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,79}$")


class DictionaryValueView(BaseModel):
    id: UUID
    category: DictionaryCategory
    code: str
    label: str
    enabled: bool
    version: int = Field(ge=1)


class CreateDictionaryValueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: DictionaryCategory
    code: str = Field(min_length=2, max_length=80)
    label: str = Field(min_length=1, max_length=120)
    enabled: bool = True

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        code = value.lower()
        if _CODE_PATTERN.fullmatch(code) is None:
            raise ValueError("code must match [a-z0-9][a-z0-9_-]{1,79}")
        return code


class PatchDictionaryValueRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        # 与 require_change 的「至少一项」等价；空对象运行时仍是 422。
        json_schema_extra={"minProperties": 1},
    )

    label: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        json_schema_extra={"not": {"type": "null"}},
    )
    enabled: bool | None = Field(default=None, json_schema_extra={"not": {"type": "null"}})

    @model_validator(mode="after")
    def require_change(self) -> "PatchDictionaryValueRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("label", "enabled"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self
