"""Contact consent facts; the contact row itself remains in the conversation domain."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, String
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class ConsentEvent(Base, TenantIDMixin, IDMixin):
    """Append-only consent decision used to derive the current purpose state."""

    __tablename__ = "consent_events"
    contact_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(12), nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        # G6-3d：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(purpose AS BINARY) IN "
            "(CAST('service' AS BINARY), CAST('marketing' AS BINARY))",
            name="chk_consent_events_purpose",
        ),
        CheckConstraint(
            "CAST(action AS BINARY) IN "
            "(CAST('grant' AS BINARY), CAST('withdraw' AS BINARY))",
            name="chk_consent_events_action",
        ),
        Index(
            "ix_consent_events_contact_purpose_time",
            "tenant_id",
            "contact_id",
            "purpose",
            "occurred_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_consent_events_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_consent_events_tenant",
        ),
    )
