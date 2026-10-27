"""F20.01-A rev21 private file schema on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev21_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2001a_rev21_{uuid.uuid4().hex[:12]}_test"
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


def test_rev21_private_file_schema_and_seed(isolated_rev21_engine):
    engine, config = isolated_rev21_engine
    inspector = inspect(engine)
    assert "files" in inspector.get_table_names()

    columns = {row["name"]: row for row in inspector.get_columns("files")}
    assert {
        "purpose",
        "storage_key",
        "filename",
        "declared_mime",
        "detected_mime",
        "size_bytes",
        "sha256",
        "status",
        "upload_token_hash",
        "upload_expires_at",
        "uploaded_at",
        "expires_at",
        "scan_engine",
        "scan_checked_at",
        "error_code",
        "created_by",
    } <= set(columns)
    assert columns["upload_token_hash"]["nullable"] is True
    assert columns["sha256"]["nullable"] is True
    assert columns["storage_key"]["type"].length == 255

    unique_constraints = {
        row["name"]: row["column_names"]
        for row in inspector.get_unique_constraints("files")
    }
    assert unique_constraints["uq_files_storage_key"] == ["storage_key"]
    assert unique_constraints["uq_files_upload_token_hash"] == ["upload_token_hash"]

    indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("files")
    }
    assert indexes["ix_files_tenant_status_created"] == [
        "tenant_id",
        "status",
        "created_at",
    ]

    with engine.connect() as connection:
        permissions = {
            row.code
            for row in connection.execute(
                text("SELECT code FROM permissions WHERE code LIKE 'files.%'")
            )
        }
        menu = connection.execute(
            text(
                "SELECT permission_code FROM menus "
                "WHERE route_name='files'"
            )
        ).scalar_one()
    assert permissions == {"files.read", "files.write"}
    assert menu == "files.read"

    command.downgrade(config, "f7ca0b2d4e61")
    assert "files" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    command.check(config)
