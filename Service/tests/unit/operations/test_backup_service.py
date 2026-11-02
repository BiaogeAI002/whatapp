"""T14-A backup/restore service orchestration with command boundaries."""

import json
import sys
from pathlib import Path

import pytest

from app.modules.operations import backup as backup_module
from app.modules.operations.backup import (
    BackupError,
    _ensure_test_database,
    _mysql_query,
    _restored_counts,
    _restored_external_state,
    _restored_revision,
    backup,
    create_archive,
    decrypt_archive,
    dump_database,
    encrypt_archive,
    import_database,
    restore,
    sha256_file,
)


class _Engine:
    disposed = False

    def dispose(self):
        self.disposed = True


def _manifest(tmp_path: Path):
    files_root = tmp_path / "private"
    files_root.mkdir()
    (files_root / "a.txt").write_text("alpha", encoding="utf-8")
    dump = tmp_path / "database.sql"
    dump.write_text("CREATE TABLE sample(id int);", encoding="utf-8")
    return {
        "format_version": 1,
        "source_database": "source_test",
        "migration_revision": "rev-test",
        "database": {"size": dump.stat().st_size, "sha256": sha256_file(dump)},
        "files": [
            {
                "path": "a.txt",
                "size": (files_root / "a.txt").stat().st_size,
                "sha256": sha256_file(files_root / "a.txt"),
            }
        ],
        "table_counts": {"tenants": 1},
        "external_state": {"notification_deliveries": {"unknown": 1}},
    }, dump, files_root


def _encrypted_snapshot(tmp_path: Path):
    manifest, dump, files_root = _manifest(tmp_path)
    staging = tmp_path / "staging"
    staging.mkdir()
    (staging / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (staging / "database.sql").write_bytes(dump.read_bytes())
    (staging / "private-files").mkdir()
    (staging / "private-files" / "a.txt").write_bytes(
        (files_root / "a.txt").read_bytes()
    )
    archive = tmp_path / "snapshot.tar.gz"
    encrypted = tmp_path / "snapshot.waenc"
    create_archive(staging, archive)
    encrypt_archive(archive, encrypted, "service-test-passphrase")
    return manifest, encrypted


def test_backup_orchestrates_dump_files_and_manifest(monkeypatch, tmp_path: Path):
    private = tmp_path / "source-private"
    private.mkdir()
    (private / "a.txt").write_text("alpha", encoding="utf-8")
    engine = _Engine()
    monkeypatch.setattr(backup_module, "create_engine", lambda *_args, **_kwargs: engine)
    monkeypatch.setattr(backup_module, "_counts", lambda _engine: {"tenants": 1})
    monkeypatch.setattr(
        backup_module,
        "_external_state",
        lambda _engine: {"notification_deliveries": {"unknown": 1}},
    )
    monkeypatch.setattr(
        backup_module,
        "_migration_revision",
        lambda _engine: "rev-test",
    )

    def dump(_url, output: Path, *, dump_command):
        assert dump_command == ["fake-dump"]
        output.write_text("DUMP", encoding="utf-8")

    monkeypatch.setattr(backup_module, "dump_database", dump)
    output = tmp_path / "backup.waenc"
    manifest = backup(
        database_url="mysql+pymysql://root:root@localhost:3306/source_test",
        private_dir=private,
        output=output,
        passphrase="service-test-passphrase",
        dump_command=["fake-dump"],
        source_writes_stopped=True,
    )

    assert output.read_bytes().startswith(b"WABK1")
    assert manifest["migration_revision"] == "rev-test"
    assert manifest["files"][0]["path"] == "a.txt"
    assert engine.disposed is True


def test_backup_rejects_source_change(monkeypatch, tmp_path: Path):
    private = tmp_path / "private"
    private.mkdir()
    (private / "a.txt").write_text("a", encoding="utf-8")
    counts = iter(({"tenants": 1}, {"tenants": 2}))
    monkeypatch.setattr(backup_module, "create_engine", lambda *_args, **_kwargs: _Engine())
    monkeypatch.setattr(backup_module, "_counts", lambda _engine: next(counts))
    monkeypatch.setattr(backup_module, "_external_state", lambda _engine: {})
    monkeypatch.setattr(
        backup_module,
        "dump_database",
        lambda _url, output, **_kwargs: output.write_text("dump", encoding="utf-8"),
    )

    with pytest.raises(BackupError, match="source state changed"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/source_test",
            private_dir=private,
            output=tmp_path / "backup.waenc",
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=True,
        )


def test_backup_requires_source_write_shutdown_confirmation(tmp_path: Path):
    with pytest.raises(BackupError, match="source writes stopped"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/source_test",
            private_dir=tmp_path / "private",
            output=tmp_path / "backup.waenc",
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=False,
        )


def test_backup_rejects_non_test_schema_before_engine(monkeypatch, tmp_path: Path):
    private = tmp_path / "private"
    private.mkdir()

    def fail_create_engine(*_args, **_kwargs):
        raise RuntimeError("production engine must not be created")

    monkeypatch.setattr(backup_module, "create_engine", fail_create_engine)

    with pytest.raises(BackupError, match="source database"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/production",
            private_dir=private,
            output=tmp_path / "backup.waenc",
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=True,
        )


def test_backup_removes_lock_when_engine_initialization_fails(
    monkeypatch,
    tmp_path: Path,
):
    private = tmp_path / "private"
    private.mkdir()

    def fail_create_engine(*_args, **_kwargs):
        raise RuntimeError("engine unavailable")

    monkeypatch.setattr(backup_module, "create_engine", fail_create_engine)
    output = tmp_path / "backup.waenc"

    with pytest.raises(RuntimeError, match="engine unavailable"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/source_test",
            private_dir=private,
            output=output,
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=True,
        )

    assert not output.with_name(output.name + ".lock").exists()


def test_backup_rejects_symlink_private_root(monkeypatch, tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", encoding="utf-8")
    private = tmp_path / "private"
    private.symlink_to(outside, target_is_directory=True)
    engine = _Engine()
    monkeypatch.setattr(
        backup_module,
        "create_engine",
        lambda *_args, **_kwargs: engine,
    )
    monkeypatch.setattr(backup_module, "_counts", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_external_state", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_migration_revision", lambda _engine: "rev")
    monkeypatch.setattr(
        backup_module,
        "dump_database",
        lambda _url, output, **_kwargs: output.write_text("dump", encoding="utf-8"),
    )

    with pytest.raises(BackupError, match="symbolic link"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/source_test",
            private_dir=private,
            output=tmp_path / "backup.waenc",
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=True,
        )


def test_backup_rejects_nested_symlink_private_entry(monkeypatch, tmp_path: Path):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    private = tmp_path / "private"
    private.mkdir()
    (private / "linked.txt").symlink_to(outside)
    engine = _Engine()
    monkeypatch.setattr(
        backup_module,
        "create_engine",
        lambda *_args, **_kwargs: engine,
    )
    monkeypatch.setattr(backup_module, "_counts", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_external_state", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_migration_revision", lambda _engine: "rev")
    monkeypatch.setattr(
        backup_module,
        "dump_database",
        lambda _url, output, **_kwargs: output.write_text("dump", encoding="utf-8"),
    )

    with pytest.raises(BackupError, match="symbolic link"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/source_test",
            private_dir=private,
            output=tmp_path / "backup.waenc",
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=True,
        )


def test_backup_publishes_output_atomically_with_private_permissions(
    monkeypatch,
    tmp_path: Path,
):
    private = tmp_path / "private"
    private.mkdir()
    (private / "a.txt").write_text("a", encoding="utf-8")
    monkeypatch.setattr(backup_module, "create_engine", lambda *_args, **_kwargs: _Engine())
    monkeypatch.setattr(backup_module, "_counts", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_external_state", lambda _engine: {})
    monkeypatch.setattr(
        backup_module,
        "_migration_revision",
        lambda _engine: "rev-test",
    )
    monkeypatch.setattr(
        backup_module,
        "dump_database",
        lambda _url, output, **_kwargs: output.write_text("dump", encoding="utf-8"),
    )
    output = tmp_path / "backup.waenc"

    def write_partial(archive: Path, encrypted: Path, _passphrase: str):
        del archive
        encrypted.write_bytes(b"partial")

    monkeypatch.setattr(backup_module, "encrypt_archive", write_partial)
    backup(
        database_url="mysql+pymysql://root:root@localhost:3306/source_test",
        private_dir=private,
        output=output,
        passphrase="service-test-passphrase",
        dump_command=["fake"],
        source_writes_stopped=True,
    )

    assert output.read_bytes() == b"partial"
    assert output.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.glob(".backup.waenc.partial-*")) == []


def test_backup_failure_removes_partial_output(monkeypatch, tmp_path: Path):
    private = tmp_path / "private"
    private.mkdir()
    (private / "a.txt").write_text("a", encoding="utf-8")
    monkeypatch.setattr(backup_module, "create_engine", lambda *_args, **_kwargs: _Engine())
    monkeypatch.setattr(backup_module, "_counts", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_external_state", lambda _engine: {})
    monkeypatch.setattr(backup_module, "_migration_revision", lambda _engine: "rev")
    monkeypatch.setattr(
        backup_module,
        "dump_database",
        lambda _url, output, **_kwargs: output.write_text("dump", encoding="utf-8"),
    )

    def fail_encrypt(_archive: Path, encrypted: Path, _passphrase: str):
        encrypted.write_bytes(b"partial")
        raise BackupError("encryption failed")

    monkeypatch.setattr(backup_module, "encrypt_archive", fail_encrypt)
    output = tmp_path / "backup.waenc"
    with pytest.raises(BackupError, match="encryption failed"):
        backup(
            database_url="mysql+pymysql://root:root@localhost:3306/source_test",
            private_dir=private,
            output=output,
            passphrase="service-test-passphrase",
            dump_command=["fake"],
            source_writes_stopped=True,
        )

    assert not output.exists()
    assert list(tmp_path.glob(".backup.waenc.partial-*")) == []


def test_restore_orchestrates_verified_database_and_files(monkeypatch, tmp_path: Path):
    manifest, encrypted = _encrypted_snapshot(tmp_path)
    calls = []

    def mysql_query(_url, _command, sql, database):
        calls.append(sql)
        if "information_schema.SCHEMATA" in sql:
            return [["0"]]
        return []

    monkeypatch.setattr(backup_module, "_mysql_query", mysql_query)
    monkeypatch.setattr(
        backup_module,
        "import_database",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        backup_module,
        "_restored_counts",
        lambda *_args: manifest["table_counts"],
    )
    monkeypatch.setattr(
        backup_module,
        "_restored_external_state",
        lambda *_args: manifest["external_state"],
    )
    monkeypatch.setattr(
        backup_module,
        "_restored_revision",
        lambda *_args: manifest["migration_revision"],
    )
    restored_private = tmp_path / "restored-private"

    result = restore(
        encrypted=encrypted,
        target_url="mysql+pymysql://root:root@localhost:3306/restore_target_test",
        private_dir=restored_private,
        passphrase="service-test-passphrase",
        mysql_command=["fake-mysql"],
        workers_stopped=True,
    )

    assert result == manifest
    assert (restored_private / "a.txt").read_text(encoding="utf-8") == "alpha"
    assert any("CREATE DATABASE" in sql for sql in calls)


def test_restore_drops_target_after_verification_failure(
    monkeypatch,
    tmp_path: Path,
):
    manifest, encrypted = _encrypted_snapshot(tmp_path)
    calls = []

    def mysql_query(_url, _command, sql, database):
        calls.append(sql)
        return [["0"]] if "information_schema.SCHEMATA" in sql else []

    monkeypatch.setattr(backup_module, "_mysql_query", mysql_query)
    monkeypatch.setattr(
        backup_module,
        "import_database",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        backup_module,
        "_restored_counts",
        lambda *_args: {"tenants": 99},
    )

    with pytest.raises(BackupError, match="table counts differ"):
        restore(
            encrypted=encrypted,
            target_url="mysql+pymysql://root:root@localhost:3306/restore_target_test",
            private_dir=tmp_path / "restored-private",
            passphrase="service-test-passphrase",
            mysql_command=["fake-mysql"],
            workers_stopped=True,
        )

    assert any(sql.startswith("DROP DATABASE") for sql in calls)


def test_restore_rejects_existing_target(monkeypatch, tmp_path: Path):
    _manifest_value, encrypted = _encrypted_snapshot(tmp_path)
    monkeypatch.setattr(
        backup_module,
        "_mysql_query",
        lambda *_args, **_kwargs: [["1"]],
    )

    with pytest.raises(BackupError, match="already exists"):
        restore(
            encrypted=encrypted,
            target_url="mysql+pymysql://root:root@localhost:3306/restore_target_test",
            private_dir=tmp_path / "restored-private",
            passphrase="service-test-passphrase",
            mysql_command=["fake-mysql"],
            workers_stopped=True,
        )


def test_dump_and_import_reject_non_test_schemas(tmp_path: Path):
    with pytest.raises(BackupError, match="source database"):
        dump_database(
            "mysql+pymysql://root:root@localhost:3306/production",
            tmp_path / "dump.sql",
            dump_command=[sys.executable],
        )
    with pytest.raises(BackupError, match="restore database"):
        import_database(
            "mysql+pymysql://root:root@localhost:3306/production",
            tmp_path / "dump.sql",
            mysql_command=[sys.executable],
        )


def test_database_identifier_requires_strict_test_name():
    valid = backup_module.make_url(
        "mysql+pymysql://root:root@localhost:3306/wa_backup_test"
    )
    assert _ensure_test_database(valid, field="source") == "wa_backup_test"
    invalid = backup_module.make_url(
        "mysql+pymysql://root:root@localhost:3306/wa`bad_test"
    )
    with pytest.raises(BackupError, match="identifier"):
        _ensure_test_database(invalid, field="source")


def test_dump_and_import_commands_use_stdio_successfully(tmp_path: Path):
    dump_script = tmp_path / "fake_dump.py"
    dump_script.write_text(
        "import sys\nsys.stdout.write('CREATE TABLE demo(id int);')\n",
        encoding="utf-8",
    )
    import_script = tmp_path / "fake_import.py"
    captured = tmp_path / "captured.sql"
    import_script.write_text(
        "import pathlib,sys\n"
        f"pathlib.Path({str(captured)!r}).write_text(sys.stdin.read())\n",
        encoding="utf-8",
    )
    dump = tmp_path / "dump.sql"

    dump_database(
        "mysql+pymysql://root:root@localhost:3306/source_test",
        dump,
        dump_command=[sys.executable, str(dump_script)],
    )
    import_database(
        "mysql+pymysql://root:root@localhost:3306/target_test",
        dump,
        mysql_command=[sys.executable, str(import_script)],
    )

    assert captured.read_text(encoding="utf-8") == "CREATE TABLE demo(id int);"


def test_dump_and_import_commands_propagate_stderr(tmp_path: Path):
    fail_script = tmp_path / "fail.py"
    fail_script.write_text(
        "import sys\nsys.stderr.write('expected failure')\nsys.exit(3)\n",
        encoding="utf-8",
    )
    dump = tmp_path / "dump.sql"

    with pytest.raises(BackupError, match="database dump failed"):
        dump_database(
            "mysql+pymysql://root:root@localhost:3306/source_test",
            dump,
            dump_command=[sys.executable, str(fail_script)],
        )
    dump.write_text("data", encoding="utf-8")
    with pytest.raises(BackupError, match="database import failed"):
        import_database(
            "mysql+pymysql://root:root@localhost:3306/target_test",
            dump,
            mysql_command=[sys.executable, str(fail_script)],
        )


def test_decrypt_rejects_invalid_header_and_truncated_chunk(tmp_path: Path):
    invalid = tmp_path / "invalid.waenc"
    invalid.write_bytes(b"invalid")
    with pytest.raises(BackupError, match="header"):
        decrypt_archive(invalid, tmp_path / "out.bin", "passphrase")

    source = tmp_path / "source.bin"
    source.write_bytes(b"x")
    encrypted = tmp_path / "valid.waenc"
    encrypt_archive(source, encrypted, "passphrase")
    encrypted.write_bytes(encrypted.read_bytes()[:-2])
    with pytest.raises(BackupError, match="truncated"):
        decrypt_archive(encrypted, tmp_path / "truncated.bin", "passphrase")


def test_mysql_query_parses_rows_and_reports_stderr(tmp_path: Path):
    ok_script = tmp_path / "ok_mysql.py"
    ok_script.write_text(
        "import sys\nsys.stdout.write('alpha\\t1\\nbeta\\t2\\n')\n",
        encoding="utf-8",
    )
    rows = _mysql_query(
        backup_module.make_url(
            "mysql+pymysql://root:root@localhost:3306/source_test"
        ),
        [sys.executable, str(ok_script)],
        "SELECT 1",
        "source_test",
    )
    assert rows == [["alpha", "1"], ["beta", "2"]]

    fail_script = tmp_path / "fail_mysql.py"
    fail_script.write_text(
        "import sys\nsys.stderr.write('query failed')\nsys.exit(4)\n",
        encoding="utf-8",
    )
    with pytest.raises(BackupError, match="mysql query failed"):
        _mysql_query(
            backup_module.make_url(
                "mysql+pymysql://root:root@localhost:3306/source_test"
            ),
            [sys.executable, str(fail_script)],
            "SELECT 1",
            "source_test",
        )


def test_restored_metadata_helpers(monkeypatch):
    url = backup_module.make_url(
        "mysql+pymysql://root:root@localhost:3306/target_test"
    )

    def query(_url, _command, sql, database):
        if "information_schema.TABLES" in sql:
            return [
                ["tenants"],
                ["audit_logs"],
                ["notification_deliveries"],
                ["messages"],
                ["job_runs"],
            ]
        if sql.startswith("SELECT COUNT(*) FROM `tenants`"):
            return [["1"]]
        if sql.startswith("SELECT COUNT(*) FROM `audit_logs`"):
            return [["2"]]
        if sql.startswith("SELECT COUNT(*) FROM `notification_deliveries`"):
            return [["1"]]
        if sql.startswith("SELECT COUNT(*) FROM `messages`"):
            return [["0"]]
        if sql.startswith("SELECT COUNT(*) FROM `job_runs`"):
            return [["0"]]
        if "notification_deliveries" in sql:
            return [["accepted", "1"], ["unknown", "1"]]
        if "messages" in sql:
            return []
        if "job_runs" in sql:
            return []
        if "alembic_version" in sql:
            return [["rev-a"]]
        return []

    monkeypatch.setattr(backup_module, "_mysql_query", query)
    assert _restored_counts(url, ["mysql"], "target_test") == {
        "tenants": 1,
        "audit_logs": 2,
        "notification_deliveries": 1,
        "messages": 0,
        "job_runs": 0,
    }
    assert _restored_external_state(url, ["mysql"], "target_test") == {
        "notification_deliveries": {"accepted": 1, "unknown": 1},
        "messages": {},
        "job_runs": {},
    }
    assert _restored_revision(url, ["mysql"], "target_test") == "rev-a"


def test_restored_revision_handles_empty_result(monkeypatch):
    monkeypatch.setattr(
        backup_module,
        "_mysql_query",
        lambda *_args, **_kwargs: [],
    )
    assert _restored_revision(
        backup_module.make_url(
            "mysql+pymysql://root:root@localhost:3306/target_test"
        ),
        ["mysql"],
        "target_test",
    ) is None


def test_restored_external_state_fails_closed_on_query_error(monkeypatch):
    def query(_url, _command, sql, database):
        if "information_schema.TABLES" in sql:
            return [["notification_deliveries"]]
        raise BackupError("permission denied")

    monkeypatch.setattr(backup_module, "_mysql_query", query)
    with pytest.raises(BackupError, match="permission denied"):
        _restored_external_state(
            backup_module.make_url(
                "mysql+pymysql://root:root@localhost:3306/target_test"
            ),
            ["mysql"],
            "target_test",
        )


@pytest.mark.parametrize("raw_status", [None, "NULL"])
def test_restored_external_state_normalizes_null_status(
    monkeypatch,
    raw_status,
):
    def query(_url, _command, sql, database):
        if "information_schema.TABLES" in sql:
            return [["messages"]]
        return [[raw_status, "1"]]

    monkeypatch.setattr(backup_module, "_mysql_query", query)
    assert _restored_external_state(
        backup_module.make_url(
            "mysql+pymysql://root:root@localhost:3306/target_test"
        ),
        ["mysql"],
        "target_test",
    ) == {"messages": {"NULL": 1}}
