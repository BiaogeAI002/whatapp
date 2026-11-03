"""F21.02 rev42: immutable manual reconciliation records and permission."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.modules.identity.security import ADMIN_PERMISSIONS


@pytest.fixture(scope="module")
def isolated_rev42_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102_manual_rev42_{uuid.uuid4().hex[:12]}_test"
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


def test_rev42_manual_reconciliation_shape_permission_and_roundtrip(
    isolated_rev42_engine,
):
    engine, config = isolated_rev42_engine
    inspector = inspect(engine)

    columns = {
        column["name"]: column
        for column in inspector.get_columns("message_reconciliation_records")
    }
    assert set(columns) == {
        "tenant_id",
        "id",
        "created_at",
        "updated_at",
        "version",
        "message_id",
        "actor_membership_id",
        "target_status",
        "evidence_kind",
        "evidence_ref",
        "observed_at",
        "request_hash",
    }
    assert columns["evidence_ref"]["type"].length == 255
    assert columns["request_hash"]["type"].length == 64

    uniques = inspector.get_unique_constraints(
        "message_reconciliation_records"
    )
    assert any(
        item["name"] == "uq_message_reconciliation_records_message"
        and item["column_names"] == ["tenant_id", "message_id"]
        for item in uniques
    )
    checks = {
        item["name"]
        for item in inspector.get_check_constraints(
            "message_reconciliation_records"
        )
    }
    assert {
        "chk_message_reconciliation_records_target",
        "chk_message_reconciliation_records_evidence",
    } <= checks
    foreign_keys = {
        item["name"]
        for item in inspector.get_foreign_keys(
            "message_reconciliation_records"
        )
    }
    assert {
        "fk_message_reconciliation_records_message",
        "fk_message_reconciliation_records_actor",
        "fk_message_reconciliation_records_tenant",
    } <= foreign_keys

    with engine.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code = 'messages.reconcile'"
                )
            ).scalar_one()
            == "messages.reconcile"
        )
    assert "messages.reconcile" in ADMIN_PERMISSIONS

    command.downgrade(config, "b8f3d1a6c942")
    downgraded = inspect(engine)
    assert "message_reconciliation_records" not in downgraded.get_table_names()
    with engine.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM permissions "
                    "WHERE code = 'messages.reconcile'"
                )
            ).scalar_one()
            == 0
        )

    command.upgrade(config, "head")
    assert not command.check(config)
