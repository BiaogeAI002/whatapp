"""F20.03-A tenant announcement persistence."""

from datetime import datetime

from sqlalchemy import Boolean, ForeignKeyConstraint, Index, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class Announcement(Base, TenantIDMixin, IDMixin):
    """Tenant announcement; body is safe plain text and audiences are explicit rows."""

    __tablename__ = "announcements"
    title: Mapped[str] = mapped_column(VARCHAR(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        Index(
            "ix_announcements_tenant_state_created",
            "tenant_id",
            "published",
            "expires_at",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_announcements_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_announcements_tenant",
        ),
    )


class AnnouncementAudience(Base, TenantIDMixin, IDMixin):
    """Explicit announcement-to-organization scope; an empty scope never means all."""

    __tablename__ = "announcement_audiences"
    announcement_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    organization_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "announcement_id",
            "organization_id",
            name="uq_announcement_audiences_scope",
        ),
        Index(
            "ix_announcement_audiences_tenant_announcement",
            "tenant_id",
            "announcement_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "announcement_id"],
            ["announcements.tenant_id", "announcements.id"],
            name="fk_announcement_audiences_announcement",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_announcement_audiences_organization",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_announcement_audiences_tenant",
        ),
    )
