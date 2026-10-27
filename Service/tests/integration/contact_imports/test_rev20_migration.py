"""F10.01A rev20 manual contact import schema on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev20_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f1001a_rev20_{uuid.uuid4().hex[:12]}_test"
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
    command.upgrade(config, "f7ca0b2d4e61")
    engine = create_engine(isolated_url, pool_pre_ping=True)
    try:
        yield engine, config
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def test_rev20_manual_import_schema_and_seed(isolated_rev20_engine):
    engine, config = isolated_rev20_engine
    inspector = inspect(engine)

    assert {"contact_imports", "contact_import_rows"} <= set(
        inspector.get_table_names()
    )

    import_columns = {
        row["name"]: row for row in inspector.get_columns("contact_imports")
    }
    assert {
        "source_kind",
        "source_hash",
        "config_hash",
        "default_region",
        "status",
        "counts",
        "validation_job_id",
        "processing_job_id",
        "initiator_member_id",
        "confirmed_by",
    } <= set(import_columns)
    assert "file_id" not in import_columns
    assert import_columns["source_kind"]["nullable"] is False
    assert import_columns["source_hash"]["type"].length == 64
    assert import_columns["config_hash"]["type"].length == 64
    assert import_columns["default_region"]["nullable"] is True

    import_indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("contact_imports")
    }
    assert import_indexes["ix_contact_imports_tenant_status_created"] == [
        "tenant_id",
        "status",
        "created_at",
    ]

    row_columns = {
        row["name"]: row for row in inspector.get_columns("contact_import_rows")
    }
    assert {
        "import_id",
        "row_number",
        "normalized_contact_ref",
        "phone_ciphertext",
        "display_name",
        "variables",
        "disposition",
        "selected",
        "error_codes",
        "contact_id",
    } <= set(row_columns)
    assert row_columns["phone_ciphertext"]["nullable"] is True
    assert row_columns["selected"]["nullable"] is False

    row_indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("contact_import_rows")
    }
    assert row_indexes["ix_contact_import_rows_tenant_import_disposition"] == [
        "tenant_id",
        "import_id",
        "disposition",
        "row_number",
    ]

    row_constraints = {
        row["name"] for row in inspector.get_unique_constraints(
            "contact_import_rows"
        )
    }
    assert "uq_contact_import_rows_number" in row_constraints

    with engine.connect() as connection:
        permissions = {
            row.code
            for row in connection.execute(
                text("SELECT code FROM permissions WHERE code LIKE 'contacts.%'")
            )
        }
        menus = {
            row.route_name: row.permission_code
            for row in connection.execute(
                text(
                    "SELECT route_name,permission_code FROM menus "
                    "WHERE route_name='contact-imports'"
                )
            )
        }
    assert permissions == {
        "contacts.read",
        "contacts.write",
        "contacts.pii.read",
        "contacts.consent",
        "contacts.import",
    }
    assert menus == {"contact-imports": "contacts.import"}

    command.downgrade(config, "e6b9c1d3f5a7")
    current_inspector = inspect(engine)
    assert "contact_imports" not in current_inspector.get_table_names()
    assert "contact_import_rows" not in current_inspector.get_table_names()
    command.upgrade(config, "head")
    command.check(config)
