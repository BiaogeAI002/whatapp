"""F20.03-B tenant dictionary value persistence."""

from sqlalchemy import Boolean, ForeignKeyConstraint, Index, UniqueConstraint
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class DictionaryValue(Base, TenantIDMixin, IDMixin):
    """Fixed-category selectable value; consumers retain their own historical labels."""

    __tablename__ = "dictionaries"
    category: Mapped[str] = mapped_column(VARCHAR(40), nullable=False)
    code: Mapped[str] = mapped_column(VARCHAR(80), nullable=False)
    label: Mapped[str] = mapped_column(VARCHAR(120), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "category",
            "code",
            name="uq_dictionaries_tenant_category_code",
        ),
        Index(
            "ix_dictionaries_tenant_category_enabled_created",
            "tenant_id",
            "category",
            "enabled",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_dictionaries_tenant",
        ),
    )
