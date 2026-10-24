"""F07.02 quick replies persistence."""

from sqlalchemy import Boolean, ForeignKeyConstraint, Index
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class QuickReply(Base, TenantIDMixin, IDMixin):
    """租户公共或组织专属话术；插入只影响草稿，不触发外发。"""

    __tablename__ = "quick_replies"
    organization_id: Mapped[str | None] = mapped_column(UUIDBinary())
    title: Mapped[str] = mapped_column(VARCHAR(80), nullable=False)
    category: Mapped[str | None] = mapped_column(VARCHAR(40))
    body: Mapped[str] = mapped_column(VARCHAR(4096), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        Index(
            "ix_quick_replies_tenant_org_enabled_created",
            "tenant_id",
            "organization_id",
            "enabled",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_quick_replies_organization",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_quick_replies_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_quick_replies_tenant",
        ),
    )
