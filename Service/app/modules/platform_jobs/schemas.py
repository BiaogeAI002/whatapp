"""P-only Platform Job response DTOs."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PlatformJobResourceView(BaseModel):
    type: str
    id: UUID
    url: str | None = None


class OpsRestoreEvidenceView(BaseModel):
    """F21.02-J machine-readable restore evidence; nested maps stay inline."""

    format_version: Literal[1] = 1
    job_id: UUID
    verdict: Literal["succeeded", "failed"] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    source: dict[str, str | None]
    target: dict[str, str | None]
    control_database: str
    archive: dict[str, str | int | None]
    database_dump: dict[str, str | int | None]
    files: dict[str, str | int | None]
    table_counts: dict[str, int]
    external_state_match: bool
    worker_stop: dict[str, Any]
    checks: list[dict[str, Any]]
    failure_point: str | None = None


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
    # 恒返键：仅 detail 对 kind=ops_restore 解析证据文件，列表与其余 kind 恒为 null。
    evidence: OpsRestoreEvidenceView | None = None
