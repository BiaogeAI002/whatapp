"""F21.02-H1C rev40 Platform Job command schema and migration roundtrip."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError


@pytest.fixture(scope="module")
def isolated_rev40_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102h1c_rev40_{uuid.uuid4().hex[:12]}_test"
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


def test_rev40_command_shape_permissions_and_roundtrip(isolated_rev40_engine):
    engine, config = isolated_rev40_engine
    inspector = inspect(engine)

    job_columns = {
        column["name"] for column in inspector.get_columns("platform_job_runs")
    }
    assert {
        "retry_of_job_id",
        "cancel_requested_at",
        "cancel_requested_by",
    } <= job_columns
    assert "tenant_id" not in job_columns

    idempotency_columns = {
        column["name"]
        for column in inspector.get_columns("platform_idempotency_records")
    }
    assert idempotency_columns == {
        "id",
        "created_at",
        "updated_at",
        "version",
        "platform_membership_id",
        "operation",
        "key",
        "request_hash",
        "resource_id",
        "http_status",
        "expires_at",
    }
    assert "actor_id" not in idempotency_columns

    job_uniques = {
        row["name"]: row["column_names"]
        for row in inspector.get_unique_constraints("platform_job_runs")
    }
    assert job_uniques["uq_platform_job_runs_retry_of"] == ["retry_of_job_id"]
    idempotency_uniques = {
        row["name"]: row["column_names"]
        for row in inspector.get_unique_constraints("platform_idempotency_records")
    }
    assert idempotency_uniques["uq_platform_idempotency_records_scope"] == [
        "platform_membership_id",
        "operation",
        "key",
    ]
    job_checks = {
        row["name"]
        for row in inspector.get_check_constraints("platform_job_runs")
    }
    assert "chk_platform_job_runs_cancel_request_pair" in job_checks

    with engine.connect() as connection:
        permissions = dict(
            connection.execute(
                text(
                    "SELECT code,description FROM permissions "
                    "WHERE code IN ('platform.jobs.cancel','platform.jobs.retry')"
                )
            ).all()
        )
        grants = set(
            connection.execute(
                text(
                    "SELECT prp.permission_code "
                    "FROM platform_role_permissions prp "
                    "JOIN platform_roles pr ON pr.id=prp.role_id "
                    "WHERE pr.code='platform_admin' "
                    "AND prp.permission_code IN "
                    "('platform.jobs.cancel','platform.jobs.retry')"
                )
            ).scalars()
        )
    assert permissions == {
        "platform.jobs.cancel": "P 取消平台作业",
        "platform.jobs.retry": "P 重试平台作业",
    }
    assert grants == {"platform.jobs.cancel", "platform.jobs.retry"}

    command.downgrade(config, "b8f3d1a6c942")
    downgraded = inspect(engine)
    assert "platform_idempotency_records" not in downgraded.get_table_names()
    downgraded_columns = {
        column["name"]
        for column in downgraded.get_columns("platform_job_runs")
    }
    assert not {
        "retry_of_job_id",
        "cancel_requested_at",
        "cancel_requested_by",
    } & downgraded_columns
    with engine.connect() as connection:
        remaining = connection.execute(
            text(
                "SELECT COUNT(*) FROM permissions "
                "WHERE code IN ('platform.jobs.cancel','platform.jobs.retry')"
            )
        ).scalar_one()
    assert remaining == 0

    command.upgrade(config, "head")
    command.check(config)


def test_cancel_request_columns_are_both_null_or_both_set(isolated_rev40_engine):
    engine, _ = isolated_rev40_engine
    job_id = str(uuid.uuid4())
    actor_id = str(uuid.uuid4())
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platform_job_runs "
                "(id,created_at,updated_at,version,kind,resource_type,resource_id,"
                "initiator_type,initiator_id,expected_resource_version,processed,"
                "succeeded,failed,status,attempt,lease_generation,cancel_requested_at,"
                "cancel_requested_by) VALUES "
                "(UNHEX(REPLACE(:id,'-','')),UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                "'domain_verification','domain',UNHEX(REPLACE(:resource,'-','')),"
                "'system',UNHEX(REPLACE(:actor,'-','')),1,0,0,0,'pending',0,0,"
                "NULL,NULL)"
            ),
            {"id": job_id, "resource": str(uuid.uuid4()), "actor": actor_id},
        )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE platform_job_runs SET cancel_requested_at=UTC_TIMESTAMP(6) "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": job_id},
            )
