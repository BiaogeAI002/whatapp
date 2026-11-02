"""F21.02-A rev29 Job read permission, menu and list indexes."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev29_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102a_rev29_{uuid.uuid4().hex[:12]}_test"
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


def test_rev29_job_read_permission_menu_indexes_and_roundtrip(
    isolated_rev29_engine,
):
    engine, config = isolated_rev29_engine
    indexes = {
        row["name"]: row["column_names"]
        for row in inspect(engine).get_indexes("job_runs")
    }
    assert indexes["ix_job_runs_tenant_created"] == [
        "tenant_id",
        "created_at",
        "id",
    ]
    assert indexes["ix_job_runs_tenant_status_created"] == [
        "tenant_id",
        "status",
        "created_at",
        "id",
    ]
    assert indexes["ix_job_runs_tenant_kind_created"] == [
        "tenant_id",
        "kind",
        "created_at",
        "id",
    ]

    with engine.connect() as connection:
        permission = connection.execute(
            text("SELECT description FROM permissions WHERE code='jobs.read'")
        ).scalar_one()
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.jobs'"
            )
        ).one()
    assert permission == "M 读取本租户作业"
    assert tuple(menu) == ("jobs", "jobs.read")

    command.downgrade(config, "d2a7f9c4e610")
    remaining_indexes = {
        row["name"] for row in inspect(engine).get_indexes("job_runs")
    }
    assert not {
        "ix_job_runs_tenant_created",
        "ix_job_runs_tenant_status_created",
        "ix_job_runs_tenant_kind_created",
    } & remaining_indexes
    with engine.connect() as connection:
        remaining_permission = connection.execute(
            text("SELECT COUNT(*) FROM permissions WHERE code='jobs.read'")
        ).scalar_one()
    assert remaining_permission == 0

    command.upgrade(config, "head")
    command.check(config)
