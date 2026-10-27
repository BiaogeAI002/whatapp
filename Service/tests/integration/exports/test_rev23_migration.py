"""F20.01-B/F10.01-C export and download-ticket schema on real MySQL."""

from alembic import command
from sqlalchemy import inspect, text


def test_rev23_export_and_ticket_shape_and_roundtrip(
    isolated_export_migration_engine,
):
    engine, config = isolated_export_migration_engine
    inspector = inspect(engine)
    assert {"export_jobs", "download_tickets"} <= set(
        inspector.get_table_names()
    )

    export_columns = {
        column["name"]: column
        for column in inspector.get_columns("export_jobs")
    }
    ticket_columns = {
        column["name"]: column
        for column in inspector.get_columns("download_tickets")
    }
    assert {
        "job_id",
        "dataset",
        "requested_by",
        "filters",
        "fields",
        "file_id",
        "expires_at",
    } <= set(export_columns)
    assert {
        "file_id",
        "ticket_hash",
        "subject_type",
        "subject_id",
        "auth_session_id",
        "expires_at",
        "revoked_at",
    } <= set(ticket_columns)
    assert export_columns["version"]["type"].unsigned is True
    assert ticket_columns["version"]["type"].unsigned is True

    file_columns = {
        column["name"]: column for column in inspector.get_columns("files")
    }
    assert file_columns["upload_expires_at"]["nullable"] is True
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
                    "AND tc.TABLE_NAME='files'"
                )
            )
        )
    assert "contact_import" in checks
    assert "export" in checks

    export_foreign_keys = {
        foreign_key["name"]
        for foreign_key in inspector.get_foreign_keys("export_jobs")
    }
    ticket_foreign_keys = {
        foreign_key["name"]
        for foreign_key in inspector.get_foreign_keys("download_tickets")
    }
    assert {
        "fk_export_jobs_job",
        "fk_export_jobs_requested_by",
        "fk_export_jobs_file",
    } <= export_foreign_keys
    assert {
        "fk_download_tickets_file",
        "fk_download_tickets_subject",
        "fk_download_tickets_auth_session",
    } <= ticket_foreign_keys

    command.downgrade(config, "b41f7c9d2e10")
    downgraded_tables = set(inspect(engine).get_table_names())
    assert "export_jobs" not in downgraded_tables
    assert "download_tickets" not in downgraded_tables
    downgraded_files = {
        column["name"]: column for column in inspect(engine).get_columns("files")
    }
    assert downgraded_files["upload_expires_at"]["nullable"] is False

    command.upgrade(config, "head")
    command.check(config)
