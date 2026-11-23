"""F19.01-A branding settings DTOs."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SettingView(BaseModel):
    key: str
    value: str


class SettingNamespaceView(BaseModel):
    namespace: str
    active_revision: int = Field(ge=1)
    version: int = Field(ge=1)
    entries: list[SettingView]


class SettingValueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str


class SettingCandidateView(BaseModel):
    candidate_version: int = Field(ge=1)
    base_version: int = Field(ge=0)
    validation: str


class SettingValidationError(BaseModel):
    field: str
    reason: str


class SettingRevisionView(BaseModel):
    candidate_version: int = Field(ge=1)
    base_version: int = Field(ge=0)
    validation: str
    validation_errors: list[SettingValidationError]
    origin: str
    active: bool
    values: dict[str, str]
    validation_job_id: UUID | None
    created_at: str
    version: int = Field(ge=1)


class SettingRevisionSummaryView(BaseModel):
    candidate_version: int = Field(ge=1)
    base_version: int = Field(ge=0)
    validation: str
    origin: str
    active: bool
    error_count: int = Field(ge=0)
    created_at: str


class SettingValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_version: int = Field(ge=1)


class SettingActivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_version: int = Field(ge=1)


class SettingRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_version: int = Field(ge=1)
