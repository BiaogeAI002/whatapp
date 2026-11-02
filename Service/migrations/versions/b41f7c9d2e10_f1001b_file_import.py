"""f1001b_file_import

Revision ID: b41f7c9d2e10
Revises: a8d10e3f5b72
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b41f7c9d2e10"
down_revision: str | None = "a8d10e3f5b72"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "contact_imports",
        sa.Column("file_id", sa.BINARY(length=16), nullable=True),
    )
    op.add_column(
        "contact_imports",
        sa.Column("mapping", sa.JSON(), nullable=True),
    )
    op.drop_constraint(
        "chk_contact_imports_source_kind",
        "contact_imports",
        type_="check",
    )
    op.create_check_constraint(
        "chk_contact_imports_source_kind",
        "contact_imports",
        "source_kind in ('manual','csv','xls','xlsx')",
    )
    op.create_check_constraint(
        "chk_contact_imports_source_shape",
        "contact_imports",
        "(source_kind='manual' AND file_id IS NULL AND mapping IS NULL) OR "
        "(source_kind IN ('csv','xls','xlsx') "
        "AND file_id IS NOT NULL AND mapping IS NOT NULL)",
    )
    op.create_index(
        "ix_contact_imports_tenant_file",
        "contact_imports",
        ["tenant_id", "file_id"],
    )
    op.create_foreign_key(
        "fk_contact_imports_file",
        "contact_imports",
        "files",
        ["tenant_id", "file_id"],
        ["tenant_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_contact_imports_file",
        "contact_imports",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_contact_imports_tenant_file",
        table_name="contact_imports",
    )
    op.drop_constraint(
        "chk_contact_imports_source_shape",
        "contact_imports",
        type_="check",
    )
    op.drop_constraint(
        "chk_contact_imports_source_kind",
        "contact_imports",
        type_="check",
    )
    op.create_check_constraint(
        "chk_contact_imports_source_kind",
        "contact_imports",
        "source_kind='manual'",
    )
    op.drop_column("contact_imports", "mapping")
    op.drop_column("contact_imports", "file_id")
