"""F21.01-C platform audit action index migration roundtrip."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_platform_audit_index_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2101c_rev36_{uuid.uuid4().hex[:12]}_test"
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


def test_platform_audit_action_index_roundtrips(
    isolated_platform_audit_index_engine,
):
    engine, config = isolated_platform_audit_index_engine
    index_name = "ix_platform_audit_logs_action_created"
    indexes = {
        index["name"]: index
        for index in inspect(engine).get_indexes("platform_audit_logs")
    }
    assert indexes[index_name]["column_names"] == [
        "action",
        "created_at",
        "id",
    ]

    command.downgrade(config, "b7e2c4d6f8a1")
    downgraded = {
        index["name"]
        for index in inspect(engine).get_indexes("platform_audit_logs")
    }
    assert index_name not in downgraded

    command.upgrade(config, "head")
    restored = {
        index["name"]
        for index in inspect(engine).get_indexes("platform_audit_logs")
    }
    assert index_name in restored
    command.check(config)
