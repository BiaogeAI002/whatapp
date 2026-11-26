"""T05-A API key、持久幂等与最小 API 请求记录。"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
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


class ApiKey(Base, TenantIDMixin, IDMixin):
    """租户 API key 元数据；只存 prefix 与不可逆 secret hash。"""

    __tablename__ = "api_keys"
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    prefix: Mapped[str] = mapped_column(
        VARCHAR(20, collation="ascii_bin"),
        nullable=False,
    )
    secret_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    resource_scope: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        UniqueConstraint("prefix", name="uq_api_keys_prefix"),
        # G6-3a：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('active' AS BINARY), CAST('revoked' AS BINARY), "
            "CAST('expired' AS BINARY))",
            name="chk_api_keys_status",
        ),
        Index("ix_api_keys_tenant_status", "tenant_id", "status"),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_api_keys_created_by",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_api_keys_tenant"),
    )


class IdempotencyRecord(Base, TenantIDMixin, IDMixin):
    """租户内持久幂等记录；同键不同请求 hash 由服务层返回 409。"""

    __tablename__ = "idempotency_records"
    actor_type: Mapped[str] = mapped_column(String(12), nullable=False)
    actor_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    http_status: Mapped[int | None] = mapped_column(MySQLInteger(unsigned=True))
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "actor_type",
            "actor_id",
            "operation",
            "key",
            name="uq_idempotency_records_scope",
        ),
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(actor_type AS BINARY) IN "
            "(CAST('member' AS BINARY), CAST('api_key' AS BINARY), "
            "CAST('visitor_tab' AS BINARY))",
            name="chk_idempotency_records_actor_type",
        ),
        Index(
            "ix_idempotency_records_expires",
            "tenant_id",
            "expires_at",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_idempotency_records_tenant",
        ),
    )


class ApiRequest(Base, TenantIDMixin, IDMixin):
    """有效 K 请求的最小运行观测记录；不含 header、secret 或正文。"""

    __tablename__ = "api_requests"
    api_key_id: Mapped[str | None] = mapped_column(UUIDBinary())
    actor_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    route: Mapped[str] = mapped_column(String(255), nullable=False)
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    status_code: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
    )
    duration_ms: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
    )
    trace_id: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    __table_args__ = (
        CheckConstraint(
            "status_code between 100 and 599",
            name="chk_api_requests_status_code",
        ),
        Index("ix_api_requests_tenant_created", "tenant_id", "created_at", "id"),
        Index("ix_api_requests_retention_created", "created_at", "id"),
        Index(
            "ix_api_requests_tenant_key_created",
            "tenant_id",
            "api_key_id",
            "created_at",
        ),
        Index(
            "ix_api_requests_tenant_actor_created",
            "tenant_id",
            "actor_id",
            "created_at",
        ),
        Index(
            "ix_api_requests_tenant_route_created",
            "tenant_id",
            "route",
            "created_at",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "api_key_id"],
            ["api_keys.tenant_id", "api_keys.id"],
            name="fk_api_requests_api_key",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_api_requests_tenant"
        ),
    )
