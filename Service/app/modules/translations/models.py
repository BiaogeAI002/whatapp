"""F07.03 translation job persistence（DEC07 mock-only slice）。

一行对应一次「某条消息 → 某目标语言」的翻译意图；source_text 是请求时的只读快照，
任何路径都不回写 messages。人工 confirmed_at 置位后才算可用于发送。
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class TranslationJob(Base, TenantIDMixin, IDMixin):
    """翻译任务；状态四态 pending/running/succeeded/failed，确认位独立。"""

    __tablename__ = "translation_jobs"
    job_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    source_channel: Mapped[str] = mapped_column(String(20), nullable=False)
    target_locale: Mapped[str] = mapped_column(VARCHAR(16), nullable=False)
    source_text: Mapped[str] = mapped_column(Text(4096), nullable=False)
    translated_text: Mapped[str | None] = mapped_column(Text(4096))
    provider: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    confirmed_by: Mapped[str | None] = mapped_column(UUIDBinary())
    confirmed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        UniqueConstraint("tenant_id", "job_id", name="uq_translation_jobs_job"),
        UniqueConstraint(
            "tenant_id",
            "message_id",
            "source_channel",
            "target_locale",
            name="uq_translation_jobs_natural_key",
        ),
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('running' AS BINARY), "
            "CAST('succeeded' AS BINARY), CAST('failed' AS BINARY))",
            name="chk_translation_jobs_status",
        ),
        CheckConstraint(
            "CAST(source_channel AS BINARY) IN (CAST('whatsapp' AS BINARY))",
            name="chk_translation_jobs_source_channel",
        ),
        Index(
            "ix_translation_jobs_tenant_message",
            "tenant_id",
            "message_id",
        ),
        Index(
            "ix_translation_jobs_tenant_created",
            "tenant_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_translation_jobs_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_translation_jobs_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_translation_jobs_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_translation_jobs_requested_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "confirmed_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_translation_jobs_confirmed_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_translation_jobs_tenant",
        ),
    )
