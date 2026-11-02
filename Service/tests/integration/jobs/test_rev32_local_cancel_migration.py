"""F21.02-D rev32 persisted in-flight cancellation request state."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

from app.modules.identity.models import JobRun
from app.modules.identity.schemas import JobView


@pytest.fixture(scope="module")
def isolated_rev32_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102d_rev32_{uuid.uuid4().hex[:12]}_test"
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


def test_cancel_request_is_declared_on_model_and_dto():
    assert "cancel_requested_at" in JobRun.__table__.columns
    assert "cancel_requested_by" in JobRun.__table__.columns
    assert "cancel_requested_at" in JobView.model_fields


def test_rev32_adds_nullable_cancel_request_and_roundtrips(
    isolated_rev32_engine,
):
    engine, config = isolated_rev32_engine
    inspector = inspect(engine)
    columns = {
        column["name"]: column for column in inspector.get_columns("job_runs")
    }
    assert columns["cancel_requested_at"]["nullable"] is True
    assert columns["cancel_requested_by"]["nullable"] is True

    cancel_request_fk = next(
        row
        for row in inspector.get_foreign_keys("job_runs")
        if row["name"] == "fk_job_runs_cancel_requested_by"
    )
    assert cancel_request_fk["constrained_columns"] == [
        "tenant_id",
        "cancel_requested_by",
    ]
    assert cancel_request_fk["referred_table"] == "memberships"
    assert cancel_request_fk["referred_columns"] == ["tenant_id", "id"]

    command.downgrade(config, "a6f1c8d2e947")
    columns_after_downgrade = {
        column["name"] for column in inspect(engine).get_columns("job_runs")
    }
    assert "cancel_requested_at" not in columns_after_downgrade
    assert "cancel_requested_by" not in columns_after_downgrade

    command.upgrade(config, "head")
    command.check(config)
