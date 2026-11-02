"""f1001a_manual_contacts

Revision ID: f7ca0b2d4e61
Revises: e6b9c1d3f5a7
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

revision: str = "f7ca0b2d4e61"
down_revision: str | None = "e6b9c1d3f5a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contact_imports",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("source_kind", sa.String(length=12), nullable=False),
        sa.Column(
            "source_hash",
            sa.VARCHAR(length=64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column(
            "config_hash",
            sa.VARCHAR(length=64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("default_region", sa.String(length=2), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("validation_job_id", sa.BINARY(length=16), nullable=True),
        sa.Column("processing_job_id", sa.BINARY(length=16), nullable=True),
        sa.Column("initiator_member_id", sa.BINARY(length=16), nullable=False),
        sa.Column("confirmed_by", sa.BINARY(length=16), nullable=True),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "source_kind='manual'",
            name="chk_contact_imports_source_kind",
        ),
        sa.CheckConstraint(
            "status in "
            "('validating','ready','processing','completed','failed','cancelled')",
            name="chk_contact_imports_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "initiator_member_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_contact_imports_initiator",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "validation_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_contact_imports_validation_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "processing_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_contact_imports_processing_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "confirmed_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_contact_imports_confirmed_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_contact_imports_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_contact_imports_tenant_status_created",
        "contact_imports",
        ["tenant_id", "status", "created_at"],
    )

    op.create_table(
        "contact_import_rows",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("import_id", sa.BINARY(length=16), nullable=False),
        sa.Column("row_number", MySQLInteger(unsigned=True), nullable=False),
        sa.Column(
            "normalized_contact_ref",
            sa.VARCHAR(length=64, collation="ascii_bin"),
            nullable=True,
        ),
        sa.Column("phone_ciphertext", sa.String(length=512), nullable=True),
        sa.Column("display_name", sa.VARCHAR(length=80), nullable=True),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column("disposition", sa.String(length=12), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("error_codes", sa.JSON(), nullable=False),
        sa.Column("contact_id", sa.BINARY(length=16), nullable=True),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "disposition in ('valid','error','duplicate','conflict')",
            name="chk_contact_import_rows_disposition",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["contact_imports.tenant_id", "contact_imports.id"],
            name="fk_contact_import_rows_import",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_contact_import_rows_contact",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_contact_import_rows_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "import_id",
            "row_number",
            name="uq_contact_import_rows_number",
        ),
    )
    op.create_index(
        "ix_contact_import_rows_tenant_import_disposition",
        "contact_import_rows",
        ["tenant_id", "import_id", "disposition", "row_number"],
    )

    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000176','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'contacts.import','M 手工导入联系人')"
    )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000177','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.contact-imports',NULL,"
        "'contact-imports','contacts.import',68)"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code='contacts.import'"
    )
    op.execute("DELETE FROM menus WHERE code='menu.contact-imports'")
    op.execute(
        "DELETE FROM permissions WHERE code='contacts.import'"
    )
    op.drop_table("contact_import_rows")
    op.drop_table("contact_imports")
