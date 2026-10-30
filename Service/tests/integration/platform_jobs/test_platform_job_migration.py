"""F21.02-H1A platform Job table, permission and migration roundtrip."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_platform_jobs_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102h1a_{uuid.uuid4().hex[:12]}_test"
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


def test_rev39_platform_job_shape_permission_indexes_and_roundtrip(
    isolated_platform_jobs_engine,
):
    engine, config = isolated_platform_jobs_engine
    inspector = inspect(engine)
    column_rows = {
        row["name"]: row
        for row in inspector.get_columns("platform_job_runs")
    }
    columns = set(column_rows)
    assert columns == {
        "id",
        "created_at",
        "updated_at",
        "version",
        "kind",
        "resource_type",
        "resource_id",
        "initiator_type",
        "initiator_id",
        "expected_resource_version",
        "result_resource_type",
        "result_resource_id",
        "processed",
        "succeeded",
        "failed",
        "status",
        "attempt",
        "lease_until",
        "lease_generation",
        "next_retry_at",
        "error_code",
    }
    assert not {
        "tenant_id",
        "retry_of_job_id",
        "cancel_requested_at",
        "cancel_requested_by",
    } & columns
    assert column_rows["initiator_type"]["type"].length == 20

    assert {
        row["name"] for row in inspector.get_check_constraints("platform_job_runs")
    } >= {
        "chk_platform_job_runs_status",
        "chk_platform_job_runs_initiator",
    }
    indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("platform_job_runs")
    }
    assert indexes["ix_platform_job_runs_created"] == ["created_at", "id"]
    assert indexes["ix_platform_job_runs_status_created"] == [
        "status",
        "created_at",
        "id",
    ]
    assert indexes["ix_platform_job_runs_kind_created"] == [
        "kind",
        "created_at",
        "id",
    ]

    with engine.connect() as connection:
        permission = connection.execute(
            text(
                "SELECT description FROM permissions "
                "WHERE code='platform.jobs.read'"
            )
        ).scalar_one()
        grant_count = connection.execute(
            text(
                "SELECT COUNT(*) "
                "FROM platform_role_permissions prp "
                "JOIN platform_roles pr ON pr.id=prp.role_id "
                "WHERE pr.code='platform_admin' "
                "AND prp.permission_code='platform.jobs.read'"
            )
        ).scalar_one()
    assert permission == "P 读取平台作业"
    assert grant_count == 1

    command.downgrade(config, "f2101d5e8b02")
    downgraded = inspect(engine)
    assert "platform_job_runs" not in downgraded.get_table_names()
    with engine.connect() as connection:
        remaining_permission = connection.execute(
            text(
                "SELECT COUNT(*) FROM permissions "
                "WHERE code='platform.jobs.read'"
            )
        ).scalar_one()
        remaining_grants = connection.execute(
            text(
                "SELECT COUNT(*) FROM platform_role_permissions "
                "WHERE permission_code='platform.jobs.read'"
            )
        ).scalar_one()
    assert remaining_permission == 0
    assert remaining_grants == 0

    command.upgrade(config, "head")
    command.check(config)
