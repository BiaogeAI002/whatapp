"""F10-A rev19 contact tags and consent schema on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev19_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f10a_rev19_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DATABASE_URL", isolated_url.render_as_string(hide_password=False))
    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[3] / "migrations")
    )
    config.set_main_option(
        "sqlalchemy.url", isolated_url.render_as_string(hide_password=False)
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


def test_rev19_contact_tags_consent_schema_and_seed(isolated_rev19_engine):
    engine, config = isolated_rev19_engine
    inspector = inspect(engine)

    contact_columns = {
        row["name"]: row for row in inspector.get_columns("contacts")
    }
    assert contact_columns["tags"]["nullable"] is False
    assert "JSON" in str(contact_columns["tags"]["type"]).upper()

    consent_columns = {
        row["name"]: row for row in inspector.get_columns("consent_events")
    }
    assert {
        "contact_id",
        "channel",
        "purpose",
        "action",
        "source",
        "evidence_ref",
        "policy_version",
        "occurred_at",
    } <= set(consent_columns)
    indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("consent_events")
    }
    assert indexes["ix_consent_events_contact_purpose_time"] == [
        "tenant_id",
        "contact_id",
        "purpose",
        "occurred_at",
        "id",
    ]
    foreign_keys = {
        row["name"]: row for row in inspector.get_foreign_keys("consent_events")
    }
    assert foreign_keys["fk_consent_events_contact"]["constrained_columns"] == [
        "tenant_id",
        "contact_id",
    ]

    with engine.connect() as connection:
        permission_codes = {
            row.code
            for row in connection.execute(
                text(
                    "SELECT code FROM permissions WHERE code LIKE 'contacts.%'"
                )
            )
        }
        menus = {
            row.route_name: row.permission_code
            for row in connection.execute(
                text(
                    "SELECT route_name,permission_code FROM menus "
                    "WHERE code IN ('menu.contacts','menu.consents')"
                )
            )
        }
    assert permission_codes == {
        "contacts.read",
        "contacts.write",
        "contacts.pii.read",
        "contacts.consent",
        "contacts.import",
    }
    assert menus == {
        "contacts": "contacts.read",
        "consents": "contacts.consent",
    }

    command.downgrade(config, "d5a8b0c2e4f6")
    assert "consent_events" not in inspect(engine).get_table_names()
    assert "tags" not in {
        row["name"] for row in inspect(engine).get_columns("contacts")
    }
    command.upgrade(config, "head")
    command.check(config)
