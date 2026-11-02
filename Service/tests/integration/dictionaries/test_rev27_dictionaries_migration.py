"""F20.03-B rev27 dictionary table, uniqueness and seed data."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev27_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2003b_rev27_{uuid.uuid4().hex[:12]}_test"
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


def test_rev27_dictionary_schema_seed_and_roundtrip(isolated_rev27_engine):
    engine, config = isolated_rev27_engine
    inspector = inspect(engine)
    assert "dictionaries" in inspector.get_table_names()
    columns = {
        column["name"] for column in inspector.get_columns("dictionaries")
    }
    assert {
        "tenant_id",
        "id",
        "category",
        "code",
        "label",
        "enabled",
        "created_at",
        "updated_at",
        "version",
    } <= columns
    uniques = {
        tuple(row["column_names"])
        for row in inspector.get_unique_constraints("dictionaries")
    }
    assert ("tenant_id", "category", "code") in uniques
    indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("dictionaries")
    }
    assert indexes["ix_dictionaries_tenant_category_enabled_created"] == [
        "tenant_id",
        "category",
        "enabled",
        "created_at",
        "id",
    ]

    with engine.connect() as connection:
        permissions = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code IN ('dictionaries.read','dictionaries.write')"
                )
            ).scalars()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.dictionaries'"
            )
        ).one()
    assert permissions == {"dictionaries.read", "dictionaries.write"}
    assert tuple(menu) == ("dictionaries", "dictionaries.read")

    command.downgrade(config, "a4d7e9c1b260")
    assert "dictionaries" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    command.check(config)
