"""DEC05 rev16 cleanup index on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev16_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_dec05_rev16_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "DATABASE_URL", isolated_url.render_as_string(hide_password=False)
    )
    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[3] / "migrations")
    )
    cfg.set_main_option(
        "sqlalchemy.url", isolated_url.render_as_string(hide_password=False)
    )
    command.upgrade(cfg, "head")
    engine = create_engine(isolated_url, pool_pre_ping=True)
    try:
        yield engine, cfg
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def test_rev16_cleanup_index_round_trip(isolated_rev16_engine):
    engine, cfg = isolated_rev16_engine
    indexes = {
        row["name"]: row["column_names"]
        for row in inspect(engine).get_indexes("api_requests")
    }
    assert indexes["ix_api_requests_retention_created"] == ["created_at", "id"]

    command.downgrade(cfg, "a2f15d0e2f34")
    assert "ix_api_requests_retention_created" not in {
        row["name"] for row in inspect(engine).get_indexes("api_requests")
    }
    command.upgrade(cfg, "head")
    command.check(cfg)
