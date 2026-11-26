"""Tenant-private file metadata and upload capability state."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class FileRecord(Base, TenantIDMixin, IDMixin):
    """One tenant file whose bytes remain unusable until scan completion."""

    __tablename__ = "files"
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_key: Mapped[str] = mapped_column(
        VARCHAR(255, collation="ascii_bin"),
        nullable=False,
    )
    filename: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    declared_mime: Mapped[str] = mapped_column(String(100), nullable=False)
    detected_mime: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str | None] = mapped_column(
        VARCHAR(64, collation="ascii_bin")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    upload_token_hash: Mapped[str | None] = mapped_column(
        VARCHAR(255, collation="ascii_bin")
    )
    upload_expires_at: Mapped[datetime | None] = mapped_column(
        MySQLDateTime(fsp=6),
    )
    uploaded_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    scan_engine: Mapped[str | None] = mapped_column(String(80))
    scan_checked_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    error_code: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[str | None] = mapped_column(UUIDBinary())
    __table_args__ = (
        UniqueConstraint("storage_key", name="uq_files_storage_key"),
        UniqueConstraint(
            "upload_token_hash",
            name="uq_files_upload_token_hash",
        ),
        # G6-3b：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）；
        # 复合 creator/upload_terminal_shape 仍用 IN 被本列值域守门，结构不动。
        CheckConstraint(
            "CAST(purpose AS BINARY) IN "
            "(CAST('contact_import' AS BINARY), CAST('export' AS BINARY), "
            "CAST('message_attachment' AS BINARY))",
            name="chk_files_purpose",
        ),
        CheckConstraint(
            # message_attachment 两个方向共用：入站由服务端拉取（created_by NULL），
            # 出站由 M 上传（created_by=member）。
            "(purpose IN ('contact_import','export') AND created_by IS NOT NULL) "
            "OR (purpose='message_attachment')",
            name="chk_files_creator_shape",
        ),
        # G6 下一批：字节精确，拒绝 'READY' 一类大小写变体（NO PAD，尾空格本来就
        # 不相等）；读接口的 FileView.status 是 Literal，变体会在反序列化时 500。
        CheckConstraint(
            "CAST(status AS BINARY) IN (CAST('pending_upload' AS BINARY), "
            "CAST('quarantined' AS BINARY), CAST('scanning' AS BINARY), "
            "CAST('ready' AS BINARY), CAST('rejected' AS BINARY), "
            "CAST('retrying' AS BINARY), CAST('failed' AS BINARY), "
            "CAST('deleted' AS BINARY))",
            name="chk_files_status",
        ),
        # G6 下一批：detected_mime 值域开放（嗅探/导入/导出/拒收都写），只约束规范
        # 形——非空且字节等于自身小写去空白形式；ai_ci 下 'IMAGE/PNG' 会与
        # 'image/png' 相等，读接口是 Literal，变体必须挡在写入侧。
        CheckConstraint(
            "(detected_mime IS NULL OR (CHAR_LENGTH(detected_mime) > 0 "
            "AND CAST(detected_mime AS BINARY) = "
            "CAST(LOWER(TRIM(detected_mime)) AS BINARY)))",
            name="chk_files_detected_mime",
        ),
        CheckConstraint(
            # 出站媒体复用上传三件套：pending_upload 必须允许 message_attachment，
            # 终态不再要求 created_by IS NULL（入站 NULL / 出站成员均可）。
            "(status='pending_upload' "
            "AND purpose IN ('contact_import','message_attachment') "
            "AND sha256 IS NULL AND upload_token_hash IS NOT NULL "
            "AND upload_expires_at IS NOT NULL AND created_by IS NOT NULL) OR "
            "(status<>'pending_upload' AND sha256 IS NOT NULL "
            "AND upload_token_hash IS NULL AND created_by IS NOT NULL AND "
            "((purpose='contact_import' AND upload_expires_at IS NOT NULL) "
            "OR (purpose='export' AND upload_expires_at IS NULL))) OR "
            "(status<>'pending_upload' AND purpose='message_attachment' "
            "AND sha256 IS NOT NULL AND upload_token_hash IS NULL)",
            name="chk_files_upload_terminal_shape",
        ),
        Index(
            "ix_files_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_files_retention_expiry",
            "purpose",
            "status",
            "expires_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_files_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_files_tenant",
        ),
    )
