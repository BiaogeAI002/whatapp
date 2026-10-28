"""F21.02-B rev30 pending Job cancel permission."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev30_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2102b_rev30_{uuid.uuid4().hex[:12]}_test"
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


def test_rev30_cancel_permission_does_not_duplicate_job_menu(
    isolated_rev30_engine,
):
    engine, config = isolated_rev30_engine
    with engine.connect() as connection:
        permission = connection.execute(
            text("SELECT description FROM permissions WHERE code='jobs.cancel'")
        ).scalar_one()
        job_menus = connection.execute(
            text(
                "SELECT permission_code FROM menus WHERE code='menu.jobs'"
            )
        ).scalars().all()
    assert permission == "M 取消待领取作业"
    assert job_menus == ["jobs.read"]

    command.downgrade(config, "e3b8a1c5d720")
    with engine.connect() as connection:
        remaining_permission = connection.execute(
            text("SELECT COUNT(*) FROM permissions WHERE code='jobs.cancel'")
        ).scalar_one()
        remaining_menu = connection.execute(
            text("SELECT COUNT(*) FROM menus WHERE code='menu.jobs'")
        ).scalar_one()
    assert remaining_permission == 0
    assert remaining_menu == 1

    command.upgrade(config, "head")
    command.check(config)
