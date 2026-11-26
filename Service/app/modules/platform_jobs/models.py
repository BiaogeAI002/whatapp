"""Global platform Job rows, physically separate from tenant Jobs."""

from datetime import datetime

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
from app.modules.identity.models import IDMixin


class PlatformJobRun(Base, IDMixin):
    """A P-scoped global Job with rev40 cancel/retry command metadata."""

    __tablename__ = "platform_job_runs"
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    initiator_type: Mapped[str] = mapped_column(String(20), nullable=False)
    initiator_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    expected_resource_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
    )
    result_resource_type: Mapped[str | None] = mapped_column(String(40))
    result_resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    processed: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    succeeded: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    failed: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    attempt: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
    )
    lease_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    retry_of_job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        MySQLDateTime(fsp=6)
    )
    cancel_requested_by: Mapped[str | None] = mapped_column(UUIDBinary())
    lease_generation: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        # G6-3a：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(initiator_type AS BINARY) IN "
            "(CAST('platform_member' AS BINARY), CAST('system' AS BINARY))",
            name="chk_platform_job_runs_initiator",
        ),
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('running' AS BINARY), "
            "CAST('retrying' AS BINARY), CAST('succeeded' AS BINARY), "
            "CAST('failed' AS BINARY), CAST('cancelled' AS BINARY))",
            name="chk_platform_job_runs_status",
        ),
        CheckConstraint(
            "(cancel_requested_at IS NULL AND cancel_requested_by IS NULL) OR "
            "(cancel_requested_at IS NOT NULL AND cancel_requested_by IS NOT NULL)",
            name="chk_platform_job_runs_cancel_request_pair",
        ),
        UniqueConstraint(
            "retry_of_job_id",
            name="uq_platform_job_runs_retry_of",
        ),
        ForeignKeyConstraint(
            ["retry_of_job_id"],
            ["platform_job_runs.id"],
            name="fk_platform_job_runs_retry_of",
        ),
        ForeignKeyConstraint(
            ["cancel_requested_by"],
            ["platform_memberships.id"],
            name="fk_platform_job_runs_cancel_requested_by",
        ),
        Index("ix_platform_job_runs_created", "created_at", "id"),
        Index(
            "ix_platform_job_runs_status_created",
            "status",
            "created_at",
            "id",
        ),
        Index(
            "ix_platform_job_runs_kind_created",
            "kind",
            "created_at",
            "id",
        ),
    )


class PlatformIdempotencyRecord(Base, IDMixin):
    """P-command idempotency; platform membership identity replaces tenant actor."""

    __tablename__ = "platform_idempotency_records"
    platform_membership_id: Mapped[str] = mapped_column(
        UUIDBinary(),
        nullable=False,
    )
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    http_status: Mapped[int | None] = mapped_column(MySQLInteger(unsigned=True))
    expires_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6),
        nullable=False,
    )
    __table_args__ = (
        UniqueConstraint(
            "platform_membership_id",
            "operation",
            "key",
            name="uq_platform_idempotency_records_scope",
        ),
        Index(
            "ix_platform_idempotency_records_expires",
            "expires_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["platform_membership_id"],
            ["platform_memberships.id"],
            name="fk_platform_idempotency_records_membership",
        ),
    )
