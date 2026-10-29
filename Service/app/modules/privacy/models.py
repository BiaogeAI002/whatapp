"""Privacy request state for approved export/erase Job creation."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class PrivacyRequest(Base, TenantIDMixin, IDMixin):
    """Versioned request whose approval is the only path to a privacy Job."""

    __tablename__ = "privacy_requests"
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    decision: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    decided_by: Mapped[str | None] = mapped_column(UUIDBinary())
    decided_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    decision_reason: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        CheckConstraint(
            "subject_type in ('contact','visitor','site_identity')",
            name="chk_privacy_requests_subject_type",
        ),
        CheckConstraint(
            "action in ('export','erase')",
            name="chk_privacy_requests_action",
        ),
        CheckConstraint(
            "decision in ('pending','approved','rejected')",
            name="chk_privacy_requests_decision",
        ),
        CheckConstraint(
            "(decision='pending' AND decided_by IS NULL AND decided_at IS NULL "
            "AND job_id IS NULL) OR "
            "(decision='approved' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND job_id IS NOT NULL AND decision_reason IS NULL) OR "
            "(decision='rejected' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND job_id IS NULL AND decision_reason IS NOT NULL)",
            name="chk_privacy_requests_decision_shape",
        ),
        Index(
            "ix_privacy_requests_tenant_created",
            "tenant_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_privacy_requests_tenant_decision_created",
            "tenant_id",
            "decision",
            "created_at",
            "id",
        ),
        UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_privacy_requests_tenant_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_privacy_requests_requested_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decided_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_privacy_requests_decided_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_privacy_requests_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_requests_tenant",
        ),
    )
