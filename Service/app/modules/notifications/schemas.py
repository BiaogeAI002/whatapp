"""Sanitized notification read and retry DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

NotificationStatus = Literal[
    "pending",
    "processing",
    "retrying",
    "accepted",
    "failed",
    "unknown",
]


class NotificationAttemptView(BaseModel):
    attempt_no: int
    outcome: Literal["accepted", "failed", "unknown"]
    provider_id: str | None
    error_code: str | None
    trace_id: str
    created_at: datetime


class NotificationLogView(BaseModel):
    id: UUID
    kind: Literal["member_invitation", "password_reset"]
    channel: Literal["email"]
    destination_masked: str
    status: NotificationStatus
    attempt_count: int
    retryable: bool
    next_attempt_at: datetime | None
    provider_id: str | None
    last_error_code: str | None
    created_at: datetime
    updated_at: datetime
    version: int
    attempts: list[NotificationAttemptView]
