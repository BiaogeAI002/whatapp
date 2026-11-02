"""F21.02-C rev31 safe retry permission and immutable lineage."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.modules.identity.models import JobRun
from app.modules.identity.schemas import JobView


@pytest.fixture(scope="module")
def isolated_rev31_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102c_rev31_{uuid.uuid4().hex[:12]}_test"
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


def test_retry_lineage_is_declared_on_model_and_dto():
    assert "retry_of_job_id" in JobRun.__table__.columns
    assert "retry_of_job_id" in JobView.model_fields


def test_rev31_adds_retry_permission_lineage_and_roundtrips(
    isolated_rev31_engine,
):
    engine, config = isolated_rev31_engine
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("job_runs")}
    assert "retry_of_job_id" in columns

    unique_constraints = {
        row["name"]: row["column_names"]
        for row in inspector.get_unique_constraints("job_runs")
    }
    assert unique_constraints["uq_job_runs_tenant_retry_of"] == [
        "tenant_id",
        "retry_of_job_id",
    ]

    retry_fk = next(
        row
        for row in inspector.get_foreign_keys("job_runs")
        if row["name"] == "fk_job_runs_retry_of"
    )
    assert retry_fk["constrained_columns"] == ["tenant_id", "retry_of_job_id"]
    assert retry_fk["referred_table"] == "job_runs"
    assert retry_fk["referred_columns"] == ["tenant_id", "id"]

    with engine.connect() as connection:
        permission = connection.execute(
            text("SELECT description FROM permissions WHERE code='jobs.retry'")
        ).scalar_one()
        menu_permission = connection.execute(
            text("SELECT permission_code FROM menus WHERE code='menu.jobs'")
        ).scalar_one()
    assert permission == "M 重试安全的失败内部作业"
    assert menu_permission == "jobs.read"

    command.downgrade(config, "f4c9b2d6e831")
    with engine.connect() as connection:
        remaining_permission = connection.execute(
            text("SELECT COUNT(*) FROM permissions WHERE code='jobs.retry'")
        ).scalar_one()
        remaining_column = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name='job_runs' "
                "AND column_name='retry_of_job_id'"
            )
        ).scalar_one()
    assert remaining_permission == 0
    assert remaining_column == 0

    command.upgrade(config, "head")
    command.check(config)
