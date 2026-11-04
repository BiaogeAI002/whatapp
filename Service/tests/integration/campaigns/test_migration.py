"""F11.01-A migration shape and seed checks on an isolated MySQL schema."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_f11_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f1101a_migration_{uuid.uuid4().hex[:12]}_test"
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


def _foreign_keys(inspector, table: str) -> dict[str, tuple[tuple[str, ...], str]]:
    return {
        row["name"]: (
            tuple(row["constrained_columns"]),
            row["referred_table"],
        )
        for row in inspector.get_foreign_keys(table)
    }


def test_f11_01a_schema_constraints_and_seed_roundtrip(isolated_f11_engine):
    engine, config = isolated_f11_engine
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    expected_tables = {
        "message_templates",
        "content_presets",
        "campaigns",
        "campaign_validations",
        "campaign_recipients",
    }
    assert expected_tables <= tables

    for table in expected_tables:
        assert tuple(
            inspector.get_pk_constraint(table)["constrained_columns"]
        ) == ("tenant_id", "id")

    assert _foreign_keys(inspector, "message_templates")[
        "fk_message_templates_connection"
    ] == (("tenant_id", "connection_id"), "business_connections")
    campaign_fks = _foreign_keys(inspector, "campaigns")
    assert campaign_fks["fk_campaigns_connection"] == (
        ("tenant_id", "connection_id"),
        "business_connections",
    )
    assert campaign_fks["fk_campaigns_template"] == (
        ("tenant_id", "message_template_id"),
        "message_templates",
    )
    assert campaign_fks["fk_campaigns_content_preset"] == (
        ("tenant_id", "content_preset_id"),
        "content_presets",
    )
    preset_uniques = {
        tuple(row["column_names"])
        for row in inspector.get_unique_constraints("content_presets")
    }
    assert ("tenant_id", "name") in preset_uniques
    assert "chk_content_presets_version" in {
        row["name"] for row in inspector.get_check_constraints("content_presets")
    }
    assert "chk_content_presets_body" in {
        row["name"] for row in inspector.get_check_constraints("content_presets")
    }
    validation_fks = _foreign_keys(inspector, "campaign_validations")
    assert validation_fks["fk_campaign_validations_campaign"] == (
        ("tenant_id", "campaign_id"),
        "campaigns",
    )
    assert validation_fks["fk_campaign_validations_job"] == (
        ("tenant_id", "job_id"),
        "job_runs",
    )
    recipient_uniques = {
        tuple(row["column_names"])
        for row in inspector.get_unique_constraints("campaign_recipients")
    }
    assert (
        "tenant_id",
        "campaign_id",
        "contact_id",
        "step",
    ) in recipient_uniques
    assert "chk_message_templates_approval" in {
        row["name"] for row in inspector.get_check_constraints("message_templates")
    }
    assert "chk_campaigns_status" in {
        row["name"] for row in inspector.get_check_constraints("campaigns")
    }
    assert "chk_campaign_recipients_eligibility" in {
        row["name"] for row in inspector.get_check_constraints("campaign_recipients")
    }

    with engine.connect() as connection:
        codes = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions WHERE code IN "
                    "('message_templates.read','message_templates.sync',"
                    "'campaigns.read','campaigns.edit')"
                )
            ).scalars()
        )
        menus = {
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT route_name,permission_code FROM menus "
                    "WHERE code IN ('menu.message-templates','menu.campaigns')"
                )
            )
        }
    assert codes == {
        "message_templates.read",
        "message_templates.sync",
        "campaigns.read",
        "campaigns.edit",
    }
    assert menus == {
        ("message-templates", "message_templates.read"),
        ("campaigns", "campaigns.read"),
    }

    command.downgrade(config, "c9e2f4a7b615")
    previous = inspect(engine)
    assert not (expected_tables & set(previous.get_table_names()))
    with engine.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM permissions WHERE code IN "
                    "('message_templates.read','message_templates.sync',"
                    "'campaigns.read','campaigns.edit')"
                )
            ).scalar_one()
            == 0
        )
        assert (
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM menus WHERE code IN "
                    "('menu.message-templates','menu.campaigns')"
                )
            ).scalar_one()
            == 0
        )

    command.upgrade(config, "head")
    command.check(config)
