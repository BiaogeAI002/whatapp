"""P-only Platform Job response DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PlatformJobResourceView(BaseModel):
    type: str
    id: UUID
    url: str | None = None


class PlatformJobView(BaseModel):
    id: UUID
    kind: str = Field(max_length=80)
    status: Literal[
        "pending",
        "running",
        "retrying",
        "succeeded",
        "failed",
        "cancelled",
    ]
    processed: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    resource: PlatformJobResourceView
    result_resource: PlatformJobResourceView | None = None
    error_code: str | None = None
    created_at: datetime
    status_url: str
    version: int = Field(ge=1)
    retry_of_job_id: UUID | None = None
    cancel_requested_at: datetime | None = None
    has_retry_child: bool = False
