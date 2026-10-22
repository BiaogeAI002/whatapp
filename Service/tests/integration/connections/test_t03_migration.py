"""T03 rev8：连接域物理结构、权限码、菜单和关键唯一约束。"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev8_engine():
    """在独立 schema 从零升级到 head，避免逐用例清库擦掉迁移 seed。"""

    base_url = os.environ.get("DATABASE_URL")
    if not base_url:
        pytest.skip("需要真实 MySQL；请设置 DATABASE_URL")

    url = make_url(base_url)
    database_name = f"wa_t03_rev8_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(url.set(database=None))
    isolated_url = url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()

    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )

    monkeypatch.setenv("DATABASE_URL", isolated_url.render_as_string(hide_password=False))
    cfg = Config()
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    cfg.set_main_option(
        "sqlalchemy.url", isolated_url.render_as_string(hide_password=False)
    )
    command.upgrade(cfg, "head")
    engine = create_engine(isolated_url, pool_pre_ping=True)

    try:
        yield engine
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def test_rev8_connection_schema_and_seed_data(isolated_rev8_engine):
    db_engine = isolated_rev8_engine
    table_names = set(inspect(db_engine).get_table_names())
    expected_tables = {
        "provider_configs",
        "onboarding_intents",
        "business_connections",
        "connection_assignments",
        "connection_events",
        "connection_event_inbox",
    }
    assert expected_tables <= table_names

    inspector = inspect(db_engine)
    intent_columns = {
        column["name"] for column in inspector.get_columns("onboarding_intents")
    }
    assert {"qr_generation", "last_qr_at", "expires_at", "consumed_at"} <= intent_columns
    assert not {"state_hash", "nonce_hash"} & intent_columns

    business_columns = {
        column["name"] for column in inspector.get_columns("business_connections")
    }
    assert "active_external_number_id" in business_columns

    inbox_columns = {
        column["name"] for column in inspector.get_columns("connection_event_inbox")
    }
    assert {
        "provider_event",
        "provider_event_at",
        "dedupe_key",
        "payload_hash",
        "payload",
        "status",
        "attempt",
        "processed_at",
    } <= inbox_columns

    with db_engine.connect() as connection:
        permission_codes = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions WHERE code IN "
                    "('connections.read','connections.create','connections.update','connections.revoke')"
                )
            ).scalars()
        )
        menu_rows = connection.execute(
            text(
                "SELECT code, route_name, permission_code FROM menus "
                "WHERE code IN ('menu.connections','menu.provider-configs')"
            )
        ).mappings().all()

    assert permission_codes == {
        "connections.read",
        "connections.create",
        "connections.update",
        "connections.revoke",
    }
    assert {row["route_name"] for row in menu_rows} == {"connections", "provider-configs"}
    assert {row["permission_code"] for row in menu_rows} == {"connections.read"}


def test_rev8_unique_intent_and_inbox_keys(isolated_rev8_engine):
    db_engine = isolated_rev8_engine
    inspector = inspect(db_engine)

    intent_constraints = {
        constraint["name"]: tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("onboarding_intents")
    }
    inbox_constraints = {
        constraint["name"]: tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("connection_event_inbox")
    }
    business_indexes = {
        index["name"]: (tuple(index["column_names"]), index["unique"])
        for index in inspector.get_indexes("business_connections")
    }

    assert ("tenant_id", "connection_id") in intent_constraints.values()
    assert ("tenant_id", "dedupe_key") in inbox_constraints.values()
    assert business_indexes["uq_business_connections_active_provider_number"] == (
        ("provider", "active_external_number_id"),
        True,
    )
