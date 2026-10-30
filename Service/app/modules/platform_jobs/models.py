"""Global platform Job rows, physically separate from tenant Jobs."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin


class PlatformJobRun(Base, IDMixin):
    """A P-scoped global Job; it has no tenant or future command columns."""

    __tablename__ = "platform_job_runs"
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    initiator_type: Mapped[str] = mapped_column(String(12), nullable=False)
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
    lease_generation: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        CheckConstraint(
            "initiator_type in ('platform_member','system')",
            name="chk_platform_job_runs_initiator",
        ),
        CheckConstraint(
            "status in "
            "('pending','running','retrying','succeeded','failed','cancelled')",
            name="chk_platform_job_runs_status",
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
