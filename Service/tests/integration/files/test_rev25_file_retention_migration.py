"""F20.02-B1 rev25 retention scan index on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev25_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2002b1_rev25_{uuid.uuid4().hex[:12]}_test"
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


def test_rev25_file_retention_index_roundtrip(isolated_rev25_engine):
    engine, config = isolated_rev25_engine
    indexes = {
        row["name"]: row["column_names"]
        for row in inspect(engine).get_indexes("files")
    }
    assert indexes["ix_files_retention_expiry"] == [
        "purpose",
        "status",
        "expires_at",
        "id",
    ]

    command.downgrade(config, "e14b8c7d925a")
    previous = {
        row["name"]: row["column_names"]
        for row in inspect(engine).get_indexes("files")
    }
    assert "ix_files_retention_expiry" not in previous

    command.upgrade(config, "head")
    command.check(config)
