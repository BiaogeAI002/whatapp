from sqlalchemy import inspect


def test_audit_tables_are_created_by_migration(db_engine, migrated):
    names = set(inspect(db_engine).get_table_names())
    assert {"audit_logs", "platform_audit_logs"} <= names


def test_audit_columns_and_indexes_are_present(db_engine, migrated):
    audit = inspect(db_engine).get_columns("audit_logs")
    expected = {
        "tenant_id", "actor_id", "actor_type", "action", "resource_type",
        "resource_id", "result", "trace_id", "redacted_diff", "created_at",
    }
    assert expected <= {column["name"] for column in audit}
    indexes = {index["name"] for index in inspect(db_engine).get_indexes("audit_logs")}
    assert "ix_audit_logs_tenant_created" in indexes
