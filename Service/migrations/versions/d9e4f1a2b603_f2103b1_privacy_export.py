"""f21.03b1 contact privacy export dataset

Revision ID: d9e4f1a2b603
Revises: c8d3e0f2a501
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9e4f1a2b603"
down_revision: str | None = "c8d3e0f2a501"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow approved Contact privacy requests to own export artifacts."""

    op.drop_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        "dataset IN ('import_errors','contacts','privacy_contact')",
    )
    op.execute(
        "INSERT INTO export_jobs "
        "(tenant_id,id,job_id,dataset,requested_by,filters,fields,file_id,"
        "expires_at,created_at,updated_at,version) "
        "SELECT p.tenant_id,UNHEX(REPLACE(UUID(),'-','')),p.job_id,"
        "'privacy_contact',p.requested_by,"
        "JSON_OBJECT('subject_type',p.subject_type,"
        "'subject_id',BIN_TO_UUID(p.subject_id)),"
        "JSON_ARRAY('report'),NULL,"
        "DATE_ADD(UTC_TIMESTAMP(6),INTERVAL 24 HOUR),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1 "
        "FROM privacy_requests p "
        "JOIN job_runs j ON j.tenant_id=p.tenant_id AND j.id=p.job_id "
        "WHERE p.action='export' AND p.decision='approved' "
        "AND j.kind='privacy_export' AND NOT EXISTS ("
        "SELECT 1 FROM export_jobs e "
        "WHERE e.tenant_id=p.tenant_id AND e.job_id=p.job_id)"
    )


def downgrade() -> None:
    """Remove privacy export artifacts before narrowing the dataset enum."""

    generated_files = op.get_bind().execute(
        sa.text(
            "SELECT COUNT(*) FROM export_jobs "
            "WHERE dataset='privacy_contact' AND file_id IS NOT NULL"
        )
    ).scalar_one()
    if generated_files:
        # 降级 SQL 无权删除私有文件字节；先删元数据会让完整 PII 文件失去追踪。
        raise RuntimeError("请先清理已生成的隐私导出文件，再降级 rev34")
    op.execute("DELETE FROM export_jobs WHERE dataset='privacy_contact'")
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
