"""t06a2f_keywords

Revision ID: a2f14c0d1e23
Revises: f6b8d0c3e5a7
Create Date: 2026-10-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "a2f14c0d1e23"
down_revision: str | None = "f6b8d0c3e5a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """F09 keyword rules, hits, member baselines and local scans."""

    op.create_table(
        "keyword_rules",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("phrase", VARCHAR(200), nullable=False),
        sa.Column("mode", sa.String(length=8), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "rule_version",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("created_by", sa.BINARY(length=16), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column(
            "version",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.CheckConstraint("mode in ('exact','contains')", name="chk_keyword_rules_mode"),
        sa.CheckConstraint("rule_version >= 1", name="chk_keyword_rules_version"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_rules_created_by",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_keyword_rules_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_keyword_rules"),
    )
    op.create_index(
        "ix_keyword_rules_tenant_enabled_created",
        "keyword_rules",
        ["tenant_id", "enabled", "created_at"],
    )

    op.create_table(
        "keyword_rule_versions",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("rule_id", sa.BINARY(length=16), nullable=False),
        sa.Column("rule_version", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("phrase", VARCHAR(200), nullable=False),
        sa.Column("mode", sa.String(length=8), nullable=False),
        sa.Column("created_by", sa.BINARY(length=16), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint("mode in ('exact','contains')", name="chk_keyword_rule_versions_mode"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["keyword_rules.tenant_id", "keyword_rules.id"],
            name="fk_keyword_rule_versions_rule",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_rule_versions_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_rule_versions_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_keyword_rule_versions"),
        sa.UniqueConstraint(
            "tenant_id",
            "rule_id",
            "rule_version",
            name="uq_keyword_rule_versions_rule_version",
        ),
    )

    op.create_table(
        "keyword_hit_sequences",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("latest_committed_seq", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint(
            "latest_committed_seq >= 0",
            name="chk_keyword_hit_sequences_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_hit_sequences_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_keyword_hit_sequences"),
        sa.UniqueConstraint("tenant_id", name="uq_keyword_hit_sequences_tenant"),
    )

    op.create_table(
        "keyword_hits",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("rule_id", sa.BINARY(length=16), nullable=False),
        sa.Column("rule_version", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("message_id", sa.BINARY(length=16), nullable=False),
        sa.Column("conversation_id", sa.BINARY(length=16), nullable=False),
        sa.Column("hit_seq", sa.BigInteger(), nullable=False),
        sa.Column("matched_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint("hit_seq >= 1", name="chk_keyword_hits_seq_positive"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["keyword_rules.tenant_id", "keyword_rules.id"],
            name="fk_keyword_hits_rule",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_keyword_hits_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_keyword_hits_conversation",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_keyword_hits_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_keyword_hits"),
        sa.UniqueConstraint("tenant_id", "hit_seq", name="uq_keyword_hits_tenant_seq"),
        sa.UniqueConstraint(
            "tenant_id",
            "rule_id",
            "rule_version",
            "message_id",
            name="uq_keyword_hits_rule_version_message",
        ),
    )
    op.create_index(
        "ix_keyword_hits_tenant_conversation_matched",
        "keyword_hits",
        ["tenant_id", "conversation_id", "matched_at"],
    )

    op.create_table(
        "keyword_view_baselines",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("membership_id", sa.BINARY(length=16), nullable=False),
        sa.Column("baseline_seq", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint(
            "baseline_seq >= 0",
            name="chk_keyword_view_baselines_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_view_baselines_member",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_view_baselines_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_keyword_view_baselines"),
        sa.UniqueConstraint(
            "tenant_id",
            "membership_id",
            name="uq_keyword_view_baselines_member",
        ),
    )

    op.create_table(
        "keyword_scan_runs",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("job_id", sa.BINARY(length=16), nullable=False),
        sa.Column("requested_by", sa.BINARY(length=16), nullable=False),
        sa.Column("mode", sa.String(length=12), nullable=False),
        sa.Column("from_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("to_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("rule_versions", sa.JSON(), nullable=False),
        sa.Column("started_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("finished_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("last_success_watermark", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint("mode in ('range','gap_fill')", name="chk_keyword_scan_runs_mode"),
        sa.CheckConstraint("to_at > from_at", name="chk_keyword_scan_runs_window"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_keyword_scan_runs_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_scan_runs_requested_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_scan_runs_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_keyword_scan_runs"),
        sa.UniqueConstraint("tenant_id", "job_id", name="uq_keyword_scan_runs_job"),
    )

    permission_rows = (
        ("00000000-0000-4000-8000-000000000144", "keyword_rules.read", "M 读取关键词规则"),
        ("00000000-0000-4000-8000-000000000145", "keyword_rules.write", "M 管理关键词规则"),
        ("00000000-0000-4000-8000-000000000146", "keyword_hits.read", "M 读取关键词命中"),
        ("00000000-0000-4000-8000-000000000147", "keyword_scan.run", "M 发起关键词扫描"),
    )
    for permission_id, code, description in permission_rows:
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    menu_rows = (
        ("00000000-0000-4000-8000-000000000148", "menu.keyword-rules", "keyword-rules", "keyword_rules.read", 63),
        ("00000000-0000-4000-8000-000000000149", "menu.keyword-hits", "keyword-hits", "keyword_hits.read", 64),
    )
    for menu_id, code, route, permission, sort in menu_rows:
        op.execute(
            "INSERT INTO menus "
            "(id,created_at,updated_at,version,code,parent_code,route_name,permission_code,sort) "
            f"VALUES (UNHEX(REPLACE('{menu_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}',NULL,'{route}','{permission}',{sort})"
        )


def downgrade() -> None:
    """Remove F09 local scan, hits, baselines, versions and rules."""

    op.execute(
        "DELETE FROM menus WHERE code IN "
        "('menu.keyword-rules','menu.keyword-hits')"
    )
    # 关键词能力移除后同步撤销角色授权，避免登录会话继续得到孤立权限。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('keyword_rules.read','keyword_rules.write','keyword_hits.read','keyword_scan.run')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('keyword_rules.read','keyword_rules.write','keyword_hits.read','keyword_scan.run')"
    )
    op.drop_table("keyword_scan_runs")
    op.drop_table("keyword_view_baselines")
    op.drop_table("keyword_hits")
    op.drop_table("keyword_hit_sequences")
    op.drop_table("keyword_rule_versions")
    op.drop_table("keyword_rules")
