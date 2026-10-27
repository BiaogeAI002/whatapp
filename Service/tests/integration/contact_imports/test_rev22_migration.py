"""F10.01-B rev22 file contact-import schema on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev22_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f1001b_rev22_{uuid.uuid4().hex[:12]}_test"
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


def test_rev22_file_import_shape_and_roundtrip(isolated_rev22_engine):
    engine, config = isolated_rev22_engine
    inspector = inspect(engine)

    columns = {
        column["name"]: column
        for column in inspector.get_columns("contact_imports")
    }
    assert columns["file_id"]["nullable"] is True
    assert columns["mapping"]["nullable"] is True

    with engine.connect() as connection:
        checks = " ".join(
            row.check_clause.replace("`", "").lower()
            for row in connection.execute(
                text(
                    "SELECT cc.CHECK_CLAUSE AS check_clause "
                    "FROM information_schema.TABLE_CONSTRAINTS tc "
                    "JOIN information_schema.CHECK_CONSTRAINTS cc "
                    "ON cc.CONSTRAINT_SCHEMA=tc.CONSTRAINT_SCHEMA "
                    "AND cc.CONSTRAINT_NAME=tc.CONSTRAINT_NAME "
                    "WHERE tc.CONSTRAINT_SCHEMA=DATABASE() "
                    "AND tc.TABLE_NAME='contact_imports'"
                )
            )
        )
    for source_kind in ("manual", "csv", "xls", "xlsx"):
        assert source_kind in checks
    assert "file_id is null" in checks
    assert "file_id is not null" in checks

    indexes = {
        index["name"]: index["column_names"]
        for index in inspector.get_indexes("contact_imports")
    }
    assert indexes["ix_contact_imports_tenant_file"] == [
        "tenant_id",
        "file_id",
    ]
    assert "fk_contact_imports_file" not in indexes
    foreign_keys = {
        foreign_key["name"]
        for foreign_key in inspector.get_foreign_keys("contact_imports")
    }
    assert "fk_contact_imports_file" in foreign_keys

    command.downgrade(config, "a8d10e3f5b72")
    downgraded = {
        column["name"]
        for column in inspect(engine).get_columns("contact_imports")
    }
    assert "file_id" not in downgraded
    assert "mapping" not in downgraded

    command.upgrade(config, "head")
    command.check(config)
