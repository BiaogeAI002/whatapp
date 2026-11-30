"""Read-only preflight: does the current signing key decrypt existing ciphertext?

SIGNING_SECRET（环境里通常是 `SECRET_KEY`）收紧为必填之后，非生产/演示环境里用
旧后备值加密的历史密文会静默永久不可读。受影响的是三处 AESGCM 信封表：

- `contact_import_rows.phone_ciphertext`（导入号码快照）
- `messages.recipient_snapshot_ciphertext`（出站收件人快照）
- `notification_deliveries.payload_ciphertext`（通知载荷）

本模块只做只读采样：SELECT 若干行、用当前密钥试解、报失败计数。不写库、不改数据、
不落文件，也不在启动路径上做试解（Arch 裁定：boot 不该依赖库里有采样行，空表或
连不上会误判，还会污染生产启动路径）。

换密钥前后各跑一次，两次都必须是 `failed=0`：改前确认旧 key 能解全部历史行，改后
确认新 key 接手；任何一次非零都说明还留着一批用旧值加密的行，此时下线旧值等于把
它们永久读废。
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.contact_imports.models import ContactImportRow
from app.modules.contact_imports.secrets import ImportSecretError, decrypt_import_phone
from app.modules.conversations.message_secrets import (
    MessageSecretError,
    decrypt_recipient_snapshot,
    recipient_snapshot_context,
)
from app.modules.conversations.models import Message
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.secrets import (
    NotificationSecretError,
    NotificationSecretStore,
)

DEFAULT_SAMPLE_SIZE = 20
MAX_SAMPLE_SIZE = 1000
MAX_REPORTED_FAILURES = 20

_DSN_CREDENTIALS = re.compile(r"://[^:/@\s]+:[^@/\s]*@")


@dataclass(frozen=True)
class TableReport:
    """One table's sample result; `failed_ids` is bounded for triage output."""

    table: str
    sampled: int
    failed: int
    failed_ids: tuple[str, ...]


@dataclass(frozen=True)
class PreflightReport:
    tables: tuple[TableReport, ...]

    @property
    def sampled(self) -> int:
        return sum(table.sampled for table in self.tables)

    @property
    def failed(self) -> int:
        return sum(table.failed for table in self.tables)

    @property
    def exit_code(self) -> int:
        return 0 if self.failed == 0 else 1


def check_import_rows(session: Session, settings: Settings, sample_size: int) -> TableReport:
    """Sample import phone snapshots; AAD is ``tenant:import:row``."""
    statement = (
        select(
            ContactImportRow.tenant_id,
            ContactImportRow.import_id,
            ContactImportRow.id,
            ContactImportRow.phone_ciphertext,
        )
        .where(ContactImportRow.phone_ciphertext.is_not(None))
        .order_by(ContactImportRow.id)
        .limit(sample_size)
    )
    sampled = 0
    failed: list[str] = []
    for tenant_id, import_id, row_id, envelope in session.execute(statement):
        sampled += 1
        try:
            decrypt_import_phone(
                envelope,
                context=f"{tenant_id}:{import_id}:{row_id}",
                settings=settings,
            )
        except ImportSecretError:
            failed.append(str(row_id))
    return TableReport(
        "contact_import_rows",
        sampled,
        len(failed),
        tuple(failed[:MAX_REPORTED_FAILURES]),
    )


def check_messages(session: Session, settings: Settings, sample_size: int) -> TableReport:
    """Sample outbound recipient snapshots; AAD 由 conversations 的 builder 生成。"""
    statement = (
        select(Message.id, Message.recipient_snapshot_ciphertext)
        .where(Message.recipient_snapshot_ciphertext.is_not(None))
        .order_by(Message.id)
        .limit(sample_size)
    )
    sampled = 0
    failed: list[str] = []
    for message_id, envelope in session.execute(statement):
        sampled += 1
        try:
            decrypt_recipient_snapshot(
                envelope,
                context=recipient_snapshot_context(message_id),
                settings=settings,
            )
        except MessageSecretError:
            failed.append(str(message_id))
    return TableReport(
        "messages",
        sampled,
        len(failed),
        tuple(failed[:MAX_REPORTED_FAILURES]),
    )


def check_notification_deliveries(
    session: Session, settings: Settings, sample_size: int
) -> TableReport:
    """Sample notification payloads; AAD binds tenant and delivery id."""
    store = NotificationSecretStore.from_settings(settings)
    statement = (
        select(
            NotificationDelivery.tenant_id,
            NotificationDelivery.id,
            NotificationDelivery.payload_ciphertext,
        )
        .where(NotificationDelivery.payload_ciphertext.is_not(None))
        .order_by(NotificationDelivery.id)
        .limit(sample_size)
    )
    sampled = 0
    failed: list[str] = []
    for tenant_id, delivery_id, envelope in session.execute(statement):
        sampled += 1
        try:
            store.decrypt(envelope, tenant_id=tenant_id, delivery_id=delivery_id)
        except NotificationSecretError:
            failed.append(str(delivery_id))
    return TableReport(
        "notification_deliveries",
        sampled,
        len(failed),
        tuple(failed[:MAX_REPORTED_FAILURES]),
    )


def ciphertext_preflight(
    *, settings: Settings | None = None, sample_size: int = DEFAULT_SAMPLE_SIZE
) -> PreflightReport:
    """Read-only sample of the three ciphertext tables with the current key."""
    if not 1 <= sample_size <= MAX_SAMPLE_SIZE:
        raise ValueError(f"sample_size 必须在 1..{MAX_SAMPLE_SIZE} 之间")
    resolved = settings or Settings()
    with db.session() as session:
        return PreflightReport(
            tables=(
                check_import_rows(session, resolved, sample_size),
                check_messages(session, resolved, sample_size),
                check_notification_deliveries(session, resolved, sample_size),
            )
        )


def _redact(text: str) -> str:
    return _DSN_CREDENTIALS.sub("://***@", text)


def ciphertext_preflight_cli(argv: list[str] | None = None) -> int:
    """Exit 0 all readable / 1 unreadable rows found / 2 config or database error."""
    parser = argparse.ArgumentParser(
        description="只读试解三张密文表，确认当前 SECRET_KEY 能读出历史数据"
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=DEFAULT_SAMPLE_SIZE,
        help=f"每张表采样行数（默认 {DEFAULT_SAMPLE_SIZE}，上限 {MAX_SAMPLE_SIZE}）",
    )
    args = parser.parse_args(argv)
    try:
        report = ciphertext_preflight(sample_size=args.sample_size)
    except ValueError as exc:
        print(f"error: {_redact(str(exc))}", file=sys.stderr)
        return 2
    except (SQLAlchemyError, RuntimeError) as exc:
        print(
            f"error: 数据库不可达或配置错误（{type(exc).__name__}）",
            file=sys.stderr,
        )
        return 2
    for table in report.tables:
        line = f"{table.table} sampled={table.sampled} failed={table.failed}"
        if table.failed_ids:
            line += f" failed_ids={','.join(table.failed_ids)}"
        print(line)
    print(f"total sampled={report.sampled} failed={report.failed}")
    if report.failed:
        print(
            "hint: 存在无法解密的行；不要下线旧 SECRET_KEY，先确认这些行的加密来源",
            file=sys.stderr,
        )
    return report.exit_code
