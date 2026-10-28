"""F21.01-A rev28 audit permission, menu and action index."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev28_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2101a_rev28_{uuid.uuid4().hex[:12]}_test"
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


def test_rev28_audit_permission_menu_index_and_roundtrip(isolated_rev28_engine):
    engine, config = isolated_rev28_engine
    indexes = {
        row["name"]: row["column_names"]
        for row in inspect(engine).get_indexes("audit_logs")
    }
    assert indexes["ix_audit_logs_tenant_action_created"] == [
        "tenant_id",
        "action",
        "created_at",
        "id",
    ]

    with engine.connect() as connection:
        permission = connection.execute(
            text("SELECT description FROM permissions WHERE code='audit.read'")
        ).scalar_one()
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.audit-logs'"
            )
        ).one()
    assert permission == "M 读取本租户审计日志"
    assert tuple(menu) == ("audit-logs", "audit.read")

    command.downgrade(config, "b5e8f0d2c361")
    assert "ix_audit_logs_tenant_action_created" not in {
        row["name"] for row in inspect(engine).get_indexes("audit_logs")
    }
    with engine.connect() as connection:
        remaining = connection.execute(
            text("SELECT COUNT(*) FROM permissions WHERE code='audit.read'")
        ).scalar_one()
    assert remaining == 0

    command.upgrade(config, "head")
    command.check(config)
