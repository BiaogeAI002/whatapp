"""Privacy request request/response contracts."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

PrivacySubjectType = Literal["contact", "visitor", "site_identity"]
PrivacyAction = Literal["export", "erase"]
PrivacyDecision = Literal["pending", "approved", "rejected"]


class CreatePrivacyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject_type: PrivacySubjectType
    subject_id: UUID
    action: PrivacyAction
    reason: str = Field(min_length=6, max_length=500)


class RejectPrivacyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=500)


class PrivacyRequestView(BaseModel):
    id: UUID
    subject_type: PrivacySubjectType
    subject_id: UUID
    action: PrivacyAction
    reason: str
    decision: PrivacyDecision
    requested_by: UUID
    job_id: UUID | None
    decided_by: UUID | None
    decided_at: datetime | None
    decision_reason: str | None
    created_at: datetime
    version: int = Field(ge=1)


class PrivacyApprovalView(BaseModel):
    request: PrivacyRequestView
    job: dict


class PrivacyExportView(BaseModel):
    request_id: UUID
    status: Literal[
        "pending",
        "running",
        "retrying",
        "succeeded",
        "failed",
        "cancelled",
    ]
    file_id: UUID | None
    filename: str | None
    size_bytes: int | None = Field(default=None, ge=1)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    expires_at: datetime | None
    error_code: str | None
    download_available: bool


class PrivacyEraseView(BaseModel):
    request_id: UUID
    status: Literal[
        "pending",
        "running",
        "retrying",
        "succeeded",
        "failed",
        "cancelled",
    ]
    counts: dict[str, int]
    files_deleted: int = Field(ge=0)
    completed_at: datetime | None
    error_code: str | None
    remote_copy_notice: str
