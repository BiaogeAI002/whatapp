"""dec05_domain_retention

Revision ID: c4f7a9b1d2e3
Revises: b3e16f1a2c45
Create Date: 2026-10-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c4f7a9b1d2e3"
down_revision: str | None = "b3e16f1a2c45"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    (
        "ix_auth_sessions_retention_expiry",
        "auth_sessions",
        ["expires_at", "id"],
    ),
    (
        "ix_auth_sessions_retention_status",
        "auth_sessions",
        ["status", "updated_at", "id"],
    ),
    (
        "ix_platform_sessions_retention_expiry",
        "platform_sessions",
        ["expires_at", "id"],
    ),
    (
        "ix_platform_sessions_retention_status",
        "platform_sessions",
        ["status", "updated_at", "id"],
    ),
    (
        "ix_auth_challenges_retention_expiry",
        "auth_challenges",
        ["expires_at", "id"],
    ),
    (
        "ix_auth_challenges_retention_status",
        "auth_challenges",
        ["status", "updated_at", "id"],
    ),
    (
        "ix_auth_challenges_retention_consumed",
        "auth_challenges",
        ["consumed_at", "id"],
    ),
    (
        "ix_support_sessions_retention_expiry",
        "support_sessions",
        ["expires_at", "id"],
    ),
    (
        "ix_support_sessions_retention_status",
        "support_sessions",
        ["status", "updated_at", "id"],
    ),
    (
        "ix_support_requests_retention_decision",
        "support_access_requests",
        ["decision", "updated_at", "id"],
    ),
    (
        "ix_support_grants_retention_expiry",
        "support_access_grants",
        ["expires_at", "id"],
    ),
    (
        "ix_support_grants_retention_revoked",
        "support_access_grants",
        ["revoked_at", "id"],
    ),
    (
        "ix_audit_logs_retention_created",
        "audit_logs",
        ["created_at", "id"],
    ),
    (
        "ix_keyword_hits_retention_matched",
        "keyword_hits",
        ["matched_at", "id"],
    ),
    (
        "ix_keyword_rule_versions_retention_created",
        "keyword_rule_versions",
        ["created_at", "tenant_id", "id"],
    ),
    (
        "ix_keyword_scan_runs_retention_updated",
        "keyword_scan_runs",
        ["updated_at", "id"],
    ),
)


def upgrade() -> None:
    # DEC05 清理按终态时间而不是 created_at 领取；末列 id 为每批提供稳定次序，
    # 避免为了限制批次而扫描并排序整张表。
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns, unique=False)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
