"""F20.03-A rev26 announcement tables, audience constraints and seed data."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev26_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2003a_rev26_{uuid.uuid4().hex[:12]}_test"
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


def test_rev26_announcement_schema_audience_constraints_and_seed(
    isolated_rev26_engine,
):
    engine, config = isolated_rev26_engine
    inspector = inspect(engine)
    assert {"announcements", "announcement_audiences"} <= set(
        inspector.get_table_names()
    )

    announcement_columns = {
        column["name"] for column in inspector.get_columns("announcements")
    }
    assert {
        "tenant_id",
        "id",
        "title",
        "body",
        "published",
        "expires_at",
        "created_by",
        "created_at",
        "updated_at",
        "version",
    } <= announcement_columns
    indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("announcements")
    }
    assert indexes["ix_announcements_tenant_state_created"] == [
        "tenant_id",
        "published",
        "expires_at",
        "created_at",
        "id",
    ]
    audience_uniques = {
        tuple(row["column_names"])
        for row in inspector.get_unique_constraints("announcement_audiences")
    }
    assert (
        "tenant_id",
        "announcement_id",
        "organization_id",
    ) in audience_uniques

    with engine.connect() as connection:
        permissions = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code IN ('announcements.read','announcements.write')"
                )
            ).scalars()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.announcements'"
            )
        ).one()
    assert permissions == {"announcements.read", "announcements.write"}
    assert tuple(menu) == ("announcements", "announcements.read")

    command.downgrade(config, "f2002b1a")
    previous = inspect(engine)
    assert "announcements" not in previous.get_table_names()
    assert "announcement_audiences" not in previous.get_table_names()
    command.upgrade(config, "head")
    command.check(config)
