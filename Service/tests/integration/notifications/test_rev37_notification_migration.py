"""F21.01-D notification delivery and attempt migration contract."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev37_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2101d_rev37_{uuid.uuid4().hex[:12]}_test"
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


def test_rev37_creates_delivery_and_attempt_tables(
    isolated_rev37_engine,
):
    engine, config = isolated_rev37_engine
    inspector = inspect(engine)
    assert {
        "notification_deliveries",
        "notification_attempts",
    } <= set(inspector.get_table_names())

    delivery_columns = {
        column["name"]: column
        for column in inspector.get_columns("notification_deliveries")
    }
    assert delivery_columns["channel"]["nullable"] is False
    assert delivery_columns["payload_ciphertext"]["nullable"] is True
    assert delivery_columns["payload_expires_at"]["nullable"] is False
    assert delivery_columns["lease_until"]["nullable"] is True
    assert delivery_columns["retryable"]["nullable"] is False

    indexes = {
        index["name"]: index["column_names"]
        for index in inspector.get_indexes("notification_deliveries")
    }
    assert indexes["ix_notification_deliveries_tenant_created"] == [
        "tenant_id",
        "created_at",
        "id",
    ]
    assert indexes["ix_notification_deliveries_claim"] == [
        "status",
        "next_attempt_at",
        "id",
    ]
    assert indexes["ix_notification_deliveries_payload_expiry"] == [
        "payload_expires_at",
        "id",
    ]

    with engine.connect() as connection:
        checks = set(
            connection.execute(
                text(
                    "SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS "
                    "WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_TYPE='CHECK' "
                    "AND TABLE_NAME IN "
                    "('notification_deliveries','notification_attempts')"
                )
            ).scalars()
        )
    assert {
        "chk_notification_deliveries_kind",
        "chk_notification_deliveries_channel",
        "chk_notification_deliveries_status",
        "chk_notification_deliveries_attempt_count",
        "chk_notification_attempts_outcome",
    } <= checks

    attempt_fk = next(
        row
        for row in inspector.get_foreign_keys("notification_attempts")
        if row["name"] == "fk_notification_attempts_delivery"
    )
    assert attempt_fk["constrained_columns"] == [
        "tenant_id",
        "notification_id",
    ]
    assert attempt_fk["referred_table"] == "notification_deliveries"
    assert attempt_fk["referred_columns"] == ["tenant_id", "id"]

    command.downgrade(config, "e2101c8f4a2b")
    downgraded = inspect(engine)
    assert "notification_deliveries" not in downgraded.get_table_names()
    assert "notification_attempts" not in downgraded.get_table_names()

    command.upgrade(config, "head")
    check = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "check"],
        cwd=Path(__file__).resolve().parents[3],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert check.returncode == 0, check.stdout + check.stderr
