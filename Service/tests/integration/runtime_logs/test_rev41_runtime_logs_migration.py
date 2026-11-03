"""F21.01-E runtime log permission and migration roundtrip."""

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


@pytest.fixture(scope="module")
def isolated_runtime_logs_engine():
    database_name = f"wa_f2101e_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine("mysql+pymysql://root:root@127.0.0.1:3306")
    isolated_url = f"mysql+pymysql://root:root@127.0.0.1:3306/{database_name}"
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "DATABASE_URL",
        isolated_url,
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
        isolated_url,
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


def test_rev41_runtime_logs_permission_and_roundtrip(isolated_runtime_logs_engine):
    engine, config = isolated_runtime_logs_engine
    with engine.connect() as connection:
        codes = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code='platform.runtime_logs.read'"
                )
            ).scalars()
        )
        granted = connection.execute(
            text(
                "SELECT COUNT(*) FROM platform_role_permissions rp "
                "JOIN platform_roles pr ON pr.id=rp.role_id "
                "WHERE pr.code='platform_admin' "
                "AND rp.permission_code='platform.runtime_logs.read'"
            )
        ).scalar_one()
    assert codes == {"platform.runtime_logs.read"}
    assert granted == 1
    command.downgrade(config, "b8f3d1a6c942")
    command.upgrade(config, "head")
    assert not command.check(config)
