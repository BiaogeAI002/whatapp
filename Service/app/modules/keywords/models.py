"""F09 keyword rule, hit, baseline and scan persistence."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class KeywordRule(Base, TenantIDMixin, IDMixin):
    """租户关键词规则；phrase/mode 变更创建不可变版本。"""

    __tablename__ = "keyword_rules"
    phrase: Mapped[str] = mapped_column(VARCHAR(200), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rule_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=1,
    )
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        # G6-P1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(mode AS BINARY) IN "
            "(CAST('exact' AS BINARY), CAST('contains' AS BINARY))",
            name="chk_keyword_rules_mode",
        ),
        CheckConstraint("rule_version >= 1", name="chk_keyword_rules_version"),
        Index("ix_keyword_rules_tenant_enabled_created", "tenant_id", "enabled", "created_at"),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_rules_created_by",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_keyword_rules_tenant"),
    )


class KeywordRuleVersion(Base, TenantIDMixin, IDMixin):
    """规则版本不可变快照；命中与补扫固定到该版本。"""

    __tablename__ = "keyword_rule_versions"
    rule_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    rule_version: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    phrase: Mapped[str] = mapped_column(VARCHAR(200), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "rule_id",
            "rule_version",
            name="uq_keyword_rule_versions_rule_version",
        ),
        # G6-P1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(mode AS BINARY) IN "
            "(CAST('exact' AS BINARY), CAST('contains' AS BINARY))",
            name="chk_keyword_rule_versions_mode",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["keyword_rules.tenant_id", "keyword_rules.id"],
            name="fk_keyword_rule_versions_rule",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_rule_versions_created_by",
        ),
        # 清理只处理 365 天前且不再被当前规则或任何 hit 引用的历史版本。
        Index(
            "ix_keyword_rule_versions_retention_created",
            "created_at",
            "tenant_id",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_rule_versions_tenant",
        ),
    )


class KeywordHitSequence(Base, TenantIDMixin, IDMixin):
    """租户级命中序号水位；创建 hit 时锁行递增。"""

    __tablename__ = "keyword_hit_sequences"
    latest_committed_seq: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
    )
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_keyword_hit_sequences_tenant"),
        CheckConstraint(
            "latest_committed_seq >= 0",
            name="chk_keyword_hit_sequences_nonnegative",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_hit_sequences_tenant",
        ),
    )


class KeywordHit(Base, TenantIDMixin, IDMixin):
    """消息命中事实；不复制消息正文。"""

    __tablename__ = "keyword_hits"
    rule_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    rule_version: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    hit_seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    matched_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint("tenant_id", "hit_seq", name="uq_keyword_hits_tenant_seq"),
        UniqueConstraint(
            "tenant_id",
            "rule_id",
            "rule_version",
            "message_id",
            name="uq_keyword_hits_rule_version_message",
        ),
        CheckConstraint("hit_seq >= 1", name="chk_keyword_hits_seq_positive"),
        Index(
            "ix_keyword_hits_tenant_conversation_matched",
            "tenant_id",
            "conversation_id",
            "matched_at",
        ),
        # 命中事实按 matched_at 跨租户领取，先于规则版本引用检查删除。
        Index("ix_keyword_hits_retention_matched", "matched_at", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["keyword_rules.tenant_id", "keyword_rules.id"],
            name="fk_keyword_hits_rule",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_keyword_hits_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_keyword_hits_conversation",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_keyword_hits_tenant"),
    )


class KeywordViewBaseline(Base, TenantIDMixin, IDMixin):
    """成员本人新增命中基准；普通读取不修改。"""

    __tablename__ = "keyword_view_baselines"
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    baseline_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "membership_id",
            name="uq_keyword_view_baselines_member",
        ),
        CheckConstraint("baseline_seq >= 0", name="chk_keyword_view_baselines_nonnegative"),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_view_baselines_member",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_view_baselines_tenant",
        ),
    )


class KeywordScanRun(Base, TenantIDMixin, IDMixin):
    """本地关键词扫描范围、规则版本快照与水印。"""

    __tablename__ = "keyword_scan_runs"
    job_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    requested_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    mode: Mapped[str] = mapped_column(String(12), nullable=False)
    from_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    to_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    rule_versions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    finished_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    last_success_watermark: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("tenant_id", "job_id", name="uq_keyword_scan_runs_job"),
        # G6-P1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(mode AS BINARY) IN "
            "(CAST('range' AS BINARY), CAST('gap_fill' AS BINARY))",
            name="chk_keyword_scan_runs_mode",
        ),
        CheckConstraint("to_at > from_at", name="chk_keyword_scan_runs_window"),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_keyword_scan_runs_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_keyword_scan_runs_requested_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_keyword_scan_runs_tenant",
        ),
        # 扫描行是否终态由关联 JobRun 决定；本索引支持稳定领取旧扫描行。
        Index("ix_keyword_scan_runs_retention_updated", "updated_at", "id"),
    )
