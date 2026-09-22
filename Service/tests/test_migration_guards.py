"""Migration preflights reject lossy changes before MySQL's implicit-commit DDL."""

import importlib.util
from pathlib import Path

import pytest


def _load_contract_alignment_migration():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "4f3a2c91d6e8_t02_identity_contract_alignment.py"
    )
    spec = importlib.util.spec_from_file_location("t02_contract_alignment", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_downgrade_rejects_unsigned_counter_overflow_before_ddl(monkeypatch):
    migration = _load_contract_alignment_migration()
    ddl_calls = []

    class Result:
        def __init__(self, value):
            self.value = value

        def scalar_one(self):
            return self.value

    class Bind:
        def execute(self, statement):
            sql = str(statement)
            if "CHAR_LENGTH" in sql:
                return Result(0)
            if "> 2147483647" in sql:
                return Result(1)
            return Result(0)

    class Operations:
        def get_bind(self):
            return Bind()

        def __getattr__(self, name):
            def record_ddl(*args, **kwargs):
                ddl_calls.append((name, args, kwargs))

            return record_ddl

    monkeypatch.setattr(migration, "op", Operations())

    with pytest.raises(RuntimeError, match="exceed signed INT range"):
        migration.downgrade()

    assert ddl_calls == []


def test_upgrade_mfa_envelope_prefix_preflight_is_case_sensitive(monkeypatch):
    migration = _load_contract_alignment_migration()
    statements = []
    ddl_calls = []

    class Result:
        def __init__(self, value):
            self.value = value

        def scalar_one(self):
            return self.value

    class Bind:
        def execute(self, statement):
            sql = str(statement)
            statements.append(sql)
            if "mfa_secret_ref" in sql or "pending_secret_ref" in sql:
                return Result(1)
            return Result(0)

    class Operations:
        def get_bind(self):
            return Bind()

        def __getattr__(self, name):
            def record_ddl(*args, **kwargs):
                ddl_calls.append((name, args, kwargs))

            return record_ddl

    monkeypatch.setattr(migration, "op", Operations())

    with pytest.raises(RuntimeError, match="legacy plaintext MFA values=1"):
        migration.upgrade()

    preflight = next(sql for sql in statements if "pending_secret_ref" in sql)
    assert "BINARY mfa_secret_ref" in preflight
    assert "BINARY pending_secret_ref" in preflight
    assert ddl_calls == []


@pytest.mark.parametrize(
    ("direction", "column_name", "expected_type_name"),
    (
        ("upgrade", "role_ids", "JSON"),
        ("downgrade", "role_ids_legacy", "String"),
    ),
)
def test_mysql_nullable_alters_declare_existing_type(
    monkeypatch, direction, column_name, expected_type_name
):
    migration = _load_contract_alignment_migration()
    calls = []

    class Result:
        def scalar_one(self):
            return 0

    class Bind:
        def execute(self, _statement):
            return Result()

    class Operations:
        def get_bind(self):
            return Bind()

        def __getattr__(self, name):
            def record(*args, **kwargs):
                calls.append((name, args, kwargs))

            return record

    monkeypatch.setattr(migration, "op", Operations())

    getattr(migration, direction)()

    nullable_call = next(
        call
        for call in calls
        if call[0] == "alter_column"
        and call[1][:2] == ("member_invitations", column_name)
        and call[2].get("nullable") is False
    )
    assert type(nullable_call[2]["existing_type"]).__name__ == expected_type_name
