"""f1003_contact_export

Revision ID: e14b8c7d925a
Revises: c52a8e0f3d21
Create Date: 2026-10-26
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e14b8c7d925a"
down_revision: str | None = "c52a8e0f3d21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        "dataset IN ('import_errors','contacts')",
    )


def downgrade() -> None:
    # Contact exports did not exist in rev23. Capture their files before
    # removing the metadata that points at them so both foreign-key sides
    # are cleared in a safe order.
    op.execute(
        "CREATE TEMPORARY TABLE _rev24_contact_export_files "
        "(tenant_id BINARY(16) NOT NULL, file_id BINARY(16) NOT NULL, "
        "PRIMARY KEY (tenant_id,file_id))"
    )
    op.execute(
        "INSERT INTO _rev24_contact_export_files (tenant_id,file_id) "
        "SELECT tenant_id,file_id FROM export_jobs "
        "WHERE dataset='contacts' AND file_id IS NOT NULL"
    )
    op.execute(
        "DELETE dt FROM download_tickets dt "
        "JOIN _rev24_contact_export_files pending "
        "ON pending.tenant_id=dt.tenant_id AND pending.file_id=dt.file_id"
    )
    op.execute(
        "UPDATE export_jobs SET file_id=NULL WHERE dataset='contacts'"
    )
    op.execute(
        "DELETE f FROM files f "
        "JOIN _rev24_contact_export_files pending "
        "ON pending.tenant_id=f.tenant_id AND pending.file_id=f.id"
    )
    op.execute("DELETE FROM export_jobs WHERE dataset='contacts'")
    op.execute("DROP TEMPORARY TABLE _rev24_contact_export_files")

    op.drop_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        "dataset='import_errors'",
    )
