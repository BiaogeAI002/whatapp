"""迁移往返：f06c02c7a1b2（模板发送快照列）与 c9e5f1a3b7d2（附件/回执字节精确 CHECK）。

这两条迁移此前在 Service/tests 里 0 引用、现有用例只测 head 上的行为，
upgrade→downgrade→upgrade 往返没有任何覆盖。本文件补两个独立专库模块级往返：
- f06c02c7a1b2：5 个 messages 列 + fk_messages_template，down 后必须消失，up 后必须回来；
- c9e5f1a3b7d2：两张表的 CHECK 必须是 CAST(... AS BINARY) 精确形态，down 必须回到
  legacy `IN (...)` 大小写不敏感形态（不可逆点），再 up 必须恢复精确形态。
"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

_TEMPLATE_COLUMNS = (
    "message_template_id",
    "template_version",
    "locale",
    "variables_json",
    "variables_hash",
)
_TEMPLATE_PARENT = "23da8a5dc250"
_RECEIPT_PARENT = "b7d4e9c1a2f3"
_RECEIPT_CHECKS = (
    ("message_attachments", "chk_message_attachments_media_type"),
    ("message_receipts", "chk_message_receipts_status"),
)


@pytest.fixture(scope="module")
def isolated_roundtrip_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_be2_rt_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "DATABASE_URL",
        isolated_url.render_as_string(hide_password=False),
    )
    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
    config = Config()
    config.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    config.set_main_option(
        "sqlalchemy.url",
        isolated_url.render_as_string(hide_password=False),
    )
    command.upgrade(config, "head")
    engine = create_engine(isolated_url, pool_pre_ping=True)
    try:
        yield engine, config
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def _message_columns(engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("messages")}


def _message_fk_names(engine) -> set[str]:
    return {fk["name"] for fk in inspect(engine).get_foreign_keys("messages")}


def _check_clause(engine, table: str, name: str) -> str:
    with engine.connect() as connection:
        clause = connection.execute(
            text(
                "SELECT cc.CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS cc "
                "JOIN information_schema.TABLE_CONSTRAINTS tc "
                "ON tc.CONSTRAINT_SCHEMA = cc.CONSTRAINT_SCHEMA "
                "AND tc.CONSTRAINT_NAME = cc.CONSTRAINT_NAME "
                "WHERE tc.CONSTRAINT_SCHEMA = DATABASE() "
                "AND tc.TABLE_NAME = :table AND cc.CONSTRAINT_NAME = :name"
            ),
            {"table": table, "name": name},
        ).scalar()
    assert clause, f"{table}.{name} 的 CHECK 不存在"
    return str(clause)


def test_template_send_snapshot_columns_roundtrip(isolated_roundtrip_engine):
    engine, config = isolated_roundtrip_engine
    command.upgrade(config, "head")

    assert set(_TEMPLATE_COLUMNS) <= _message_columns(engine)
    assert "fk_messages_template" in _message_fk_names(engine)

    command.downgrade(config, _TEMPLATE_PARENT)
    after_down = _message_columns(engine)
    assert not (set(_TEMPLATE_COLUMNS) & after_down), (
        f"downgrade 后模板快照列仍在: {set(_TEMPLATE_COLUMNS) & after_down}"
    )
    assert "fk_messages_template" not in _message_fk_names(engine)

    command.upgrade(config, "head")
    assert set(_TEMPLATE_COLUMNS) <= _message_columns(engine)
    assert "fk_messages_template" in _message_fk_names(engine)


def test_attachment_receipt_check_bytes_roundtrip(isolated_roundtrip_engine):
    engine, config = isolated_roundtrip_engine
    command.upgrade(config, "head")

    for table, name in _RECEIPT_CHECKS:
        clause = _check_clause(engine, table, name).upper()
        assert "CAST(" in clause and "CHARSET BINARY" in clause, (
            f"{table}.{name} 升级后不是字节精确形态: {clause}"
        )

    command.downgrade(config, _RECEIPT_PARENT)
    for table, name in _RECEIPT_CHECKS:
        clause = _check_clause(engine, table, name).upper()
        assert "CAST(" not in clause and "CHARSET BINARY" not in clause, (
            f"{table}.{name} downgrade 后没有回到 legacy IN 形态: {clause}"
        )

    command.upgrade(config, "head")
    for table, name in _RECEIPT_CHECKS:
        clause = _check_clause(engine, table, name).upper()
        assert "CAST(" in clause and "CHARSET BINARY" in clause, (
            f"{table}.{name} 再次 upgrade 后不是字节精确形态: {clause}"
        )
