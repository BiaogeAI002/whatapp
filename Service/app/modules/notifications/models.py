"""Tenant-scoped notification delivery state and immutable attempt facts."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class NotificationDelivery(Base, TenantIDMixin, IDMixin):
    """Current notification state; payload only exists until capability expiry."""

    __tablename__ = "notification_deliveries"
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="email")
    recipient_masked: Mapped[str] = mapped_column(String(255), nullable=False)
    template_key: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_ciphertext: Mapped[str | None] = mapped_column(
        VARCHAR(8192, collation="ascii_bin")
    )
    payload_expires_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    lease_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    lease_generation: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    provider_id: Mapped[str | None] = mapped_column(String(255))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    retryable: Mapped[bool] = mapped_column(nullable=False, default=False)
    __table_args__ = (
        # G6-P1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(kind AS BINARY) IN "
            "(CAST('member_invitation' AS BINARY), CAST('password_reset' AS BINARY))",
            name="chk_notification_deliveries_kind",
        ),
        # G6-P1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(channel AS BINARY) IN (CAST('email' AS BINARY))",
            name="chk_notification_deliveries_channel",
        ),
        # G6-P0：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('processing' AS BINARY), "
            "CAST('retrying' AS BINARY), CAST('accepted' AS BINARY), "
            "CAST('failed' AS BINARY), CAST('unknown' AS BINARY))",
            name="chk_notification_deliveries_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="chk_notification_deliveries_attempt_count",
        ),
        CheckConstraint(
            "lease_until is null or status='processing'",
            name="chk_notification_deliveries_lease",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_notification_deliveries_tenant",
        ),
        Index(
            "ix_notification_deliveries_tenant_created",
            "tenant_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_notification_deliveries_claim",
            "status",
            "next_attempt_at",
            "id",
        ),
        Index(
            "ix_notification_deliveries_payload_expiry",
            "payload_expires_at",
            "id",
        ),
    )


class NotificationAttempt(Base, TenantIDMixin):
    """Immutable provider attempt fact; no secret or raw provider response."""

    __tablename__ = "notification_attempts"
    id: Mapped[str] = mapped_column(
        UUIDBinary(),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    notification_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    attempt_no: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_id: Mapped[str | None] = mapped_column(String(255))
    error_code: Mapped[str | None] = mapped_column(String(80))
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6),
        nullable=False,
        default=_utcnow,
    )
    __table_args__ = (
        # G6-P1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(outcome AS BINARY) IN "
            "(CAST('accepted' AS BINARY), CAST('failed' AS BINARY), "
            "CAST('unknown' AS BINARY))",
            name="chk_notification_attempts_outcome",
        ),
        CheckConstraint(
            "attempt_no >= 1",
            name="chk_notification_attempts_number",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "notification_id"],
            ["notification_deliveries.tenant_id", "notification_deliveries.id"],
            name="fk_notification_attempts_delivery",
        ),
        UniqueConstraint(
            "tenant_id",
            "notification_id",
            "attempt_no",
            name="uq_notification_attempts_number",
        ),
        Index(
            "ix_notification_attempts_tenant_notification",
            "tenant_id",
            "notification_id",
            "created_at",
            "id",
        ),
    )
