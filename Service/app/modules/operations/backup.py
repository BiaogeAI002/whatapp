"""Encrypted local MySQL and private-file backup with verified restore."""

import hashlib
import json
import os
import re
import secrets
import shutil
import struct
import subprocess
import tarfile
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url

from app.modules.operations import restore_job

MANIFEST_NAME = "manifest.json"
DATABASE_NAME = "database.sql"
PRIVATE_FILES_NAME = "private-files"

_TABLE_COUNTS = (
    "tenants",
    "users",
    "memberships",
    "audit_logs",
    "notifications",
    "notification_deliveries",
    "notification_attempts",
    "job_runs",
    "files",
    "messages",
)


class BackupError(ValueError):
    """Backup input or restore verification failed."""


@dataclass(frozen=True)
class FileEntry:
    path: str
    size: int
    sha256: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_file_manifest(root: Path) -> list[FileEntry]:
    # 根目录本身可能指向私有目录之外；先拒绝链接，避免递归时静默打包外部文件。
    if root.is_symlink():
        raise BackupError(f"private files directory is a symbolic link: {root}")
    if not root.exists() or not root.is_dir():
        raise BackupError("private files directory does not exist")
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise BackupError(f"private files contain symbolic link: {path}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise BackupError(f"private files contain non-regular file: {path}")
        relative = path.relative_to(root).as_posix()
        if relative == MANIFEST_NAME or relative == DATABASE_NAME:
            raise BackupError("private files contain reserved backup names")
        entries.append(
            FileEntry(
                path=relative,
                size=path.stat().st_size,
                sha256=sha256_file(path),
            )
        )
    return entries


def verify_file_manifest(root: Path, entries: list[FileEntry]) -> None:
    if root.is_symlink():
        raise BackupError(f"private files directory is a symbolic link: {root}")
    expected = {entry.path: entry for entry in entries}
    actual = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise BackupError(f"private files contain symbolic link: {path}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise BackupError(f"private files contain non-regular file: {path}")
        actual.add(path.relative_to(root).as_posix())
    if actual != set(expected):
        missing = sorted(set(expected) - actual)
        extra = sorted(actual - set(expected))
        raise BackupError(f"private file set mismatch missing={missing} extra={extra}")
    for relative, entry in expected.items():
        path = root / relative
        if path.stat().st_size != entry.size or sha256_file(path) != entry.sha256:
            raise BackupError(f"private file hash mismatch: {relative}")


def _ensure_test_database(url: URL, *, field: str) -> str:
    database = url.database or ""
    if len(database) > 64 or re.fullmatch(
        r"[A-Za-z0-9_]+_test",
        database,
    ) is None:
        raise BackupError(
            f"{field} test schema identifier is invalid"
        )
    return database


def _require_workers_stopped(workers_stopped: bool) -> None:
    if not workers_stopped:
        raise BackupError("restore requires explicit worker shutdown confirmation")


def _counts(engine) -> dict[str, int]:
    available = set(inspect(engine).get_table_names())
    counts: dict[str, int] = {}
    with engine.connect() as connection:
        for table in _TABLE_COUNTS:
            if table in available:
                counts[table] = int(
                    connection.execute(text(f"SELECT COUNT(*) FROM `{table}`"))
                    .scalar_one()
                )
    return counts


def _external_state(engine) -> dict[str, dict[str, int]]:
    queries = {
        "notification_deliveries": (
            "SELECT status,COUNT(*) FROM notification_deliveries GROUP BY status"
        ),
        "messages": "SELECT status,COUNT(*) FROM messages GROUP BY status",
        "job_runs": "SELECT status,COUNT(*) FROM job_runs GROUP BY status",
    }
    available = set(inspect(engine).get_table_names())
    result: dict[str, dict[str, int]] = {}
    with engine.connect() as connection:
        for table, query in queries.items():
            if table not in available:
                continue
            result[table] = {
                _state_key(status): int(count)
                for status, count in connection.execute(text(query)).all()
            }
    return result


def _state_key(value: Any) -> str:
    # SQLAlchemy 返回 NULL，而 MySQL batch CLI 输出字面量 NULL；统一成同一键后再比较。
    if value is None or value == "NULL":
        return "NULL"
    return str(value)


def dump_database(
    database_url: str,
    output: Path,
    *,
    dump_command: list[str],
) -> None:
    url = make_url(database_url)
    database = _ensure_test_database(url, field="source database")
    command = [
        *dump_command,
        "--host",
        url.host or "127.0.0.1",
        "--port",
        str(url.port or 3306),
        "--user",
        url.username or "",
        "--single-transaction",
        "--routines",
        "--triggers",
        database,
    ]
    env = {**os.environ, "MYSQL_PWD": url.password or ""}
    with output.open("wb") as handle:
        completed = subprocess.run(
            command,
            shell=False,
            check=False,
            stdout=handle,
            stderr=subprocess.PIPE,
            env=env,
        )
    if completed.returncode != 0:
        raise BackupError(
            f"database dump failed: {completed.stderr.decode(errors='replace')[:500]}"
        )


def import_database(
    database_url: str,
    source: Path,
    *,
    mysql_command: list[str],
) -> None:
    url = make_url(database_url)
    database = _ensure_test_database(url, field="restore database")
    command = [
        *mysql_command,
        "--host",
        url.host or "127.0.0.1",
        "--port",
        str(url.port or 3306),
        "--user",
        url.username or "",
        database,
    ]
    env = {**os.environ, "MYSQL_PWD": url.password or ""}
    with source.open("rb") as handle:
        completed = subprocess.run(
            command,
            shell=False,
            check=False,
            stdin=handle,
            capture_output=True,
            env=env,
        )
    if completed.returncode != 0:
        raise BackupError(
            f"database import failed: {completed.stderr.decode(errors='replace')[:500]}"
        )


def encrypt_archive(archive: Path, encrypted: Path, passphrase: str) -> None:
    if not passphrase:
        raise BackupError("backup passphrase is required")
    salt = secrets.token_bytes(16)
    base_nonce = secrets.token_bytes(8)
    key = _backup_key(passphrase, salt)
    with archive.open("rb") as source, encrypted.open("wb") as output:
        output.write(b"WABK2")
        output.write(salt)
        output.write(base_nonce)
        counter = 0
        while chunk := source.read(1024 * 1024):
            nonce = base_nonce + counter.to_bytes(4, "big")
            encrypted_chunk = AESGCM(key).encrypt(nonce, chunk, b"WABK2")
            output.write(struct.pack(">I", len(encrypted_chunk)))
            output.write(encrypted_chunk)
            counter += 1
        # 认证结束块绑定完整流；在数据块边界截断也不能被识别为完整备份。
        nonce = base_nonce + counter.to_bytes(4, "big")
        terminal = AESGCM(key).encrypt(nonce, b"", b"WABK2:end")
        output.write(struct.pack(">I", len(terminal)))
        output.write(terminal)


def decrypt_archive(encrypted: Path, archive: Path, passphrase: str) -> None:
    if not passphrase:
        raise BackupError("backup passphrase is required")
    try:
        with encrypted.open("rb") as source, archive.open("wb") as output:
            if source.read(5) != b"WABK2":
                raise BackupError("encrypted backup header is invalid")
            salt = source.read(16)
            base_nonce = source.read(8)
            if len(salt) != 16 or len(base_nonce) != 8:
                raise BackupError("encrypted backup header is truncated")
            key = _backup_key(passphrase, salt)
            counter = 0
            finished = False
            while header := source.read(4):
                if len(header) != 4:
                    raise BackupError("encrypted backup chunk is truncated")
                length = struct.unpack(">I", header)[0]
                if not 16 <= length <= 1024 * 1024 + 16:
                    raise BackupError("encrypted backup chunk length is invalid")
                encrypted_chunk = source.read(length)
                if len(encrypted_chunk) != length:
                    raise BackupError("encrypted backup chunk is truncated")
                nonce = base_nonce + counter.to_bytes(4, "big")
                try:
                    cleartext = AESGCM(key).decrypt(
                        nonce,
                        encrypted_chunk,
                        b"WABK2:end" if length == 16 else b"WABK2",
                    )
                except Exception as exc:
                    raise BackupError("backup authentication failed") from exc
                if length == 16:
                    if source.read(1):
                        raise BackupError("encrypted backup has trailing data")
                    finished = True
                    break
                output.write(cleartext)
                counter += 1
            if not finished:
                raise BackupError("encrypted backup end authentication is missing")
    except OSError as exc:
        raise BackupError("backup encryption file cannot be read") from exc


def _backup_key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(
        passphrase.encode("utf-8")
    )


def safe_extract_archive(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as bundle:
        for member in bundle.getmembers():
            member_path = Path(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise BackupError(f"unsafe archive path: {member.name}")
            if member.issym() or member.islnk() or member.isdev():
                raise BackupError(
                    f"unsafe archive member type: {member.name}"
                )
            target = destination / member_path
            try:
                target.resolve().relative_to(destination.resolve())
            except ValueError as exc:
                raise BackupError(f"unsafe archive path: {member.name}") from exc
        bundle.extractall(destination, filter="data")


def _write_manifest(root: Path, manifest: dict[str, Any]) -> None:
    (root / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_manifest(root: Path) -> dict[str, Any]:
    path = root / MANIFEST_NAME
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupError("backup manifest is missing or invalid") from exc
    if value.get("format_version") != 1:
        raise BackupError("backup manifest version is unsupported")
    return value


def create_archive(root: Path, archive: Path) -> None:
    with tarfile.open(archive, "w:gz") as bundle:
        for path in sorted(root.rglob("*")):
            bundle.add(path, arcname=path.relative_to(root).as_posix(), recursive=False)


def backup(
    *,
    database_url: str,
    private_dir: Path,
    output: Path,
    passphrase: str,
    dump_command: list[str],
    source_writes_stopped: bool,
) -> dict[str, Any]:
    if not source_writes_stopped:
        raise BackupError(
            "backup requires explicit source writes stopped confirmation"
        )
    # schema 校验先于任何数据库连接，避免只读计数阶段无意指向 production。
    _ensure_test_database(
        make_url(database_url),
        field="source database",
    )
    if private_dir.is_symlink():
        raise BackupError(
            f"private files directory is a symbolic link: {private_dir}"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise BackupError("backup output already exists")
    lock_path = output.with_name(output.name + ".lock")
    try:
        lock_fd = os.open(
            lock_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except FileExistsError as exc:
        raise BackupError("backup output is already in progress") from exc
    partial_output = output.with_name(
        f".{output.name}.partial-{secrets.token_hex(8)}"
    )
    engine = None
    try:
        engine = create_engine(database_url, pool_pre_ping=True)
        with tempfile.TemporaryDirectory(prefix="wa-t14a-backup-") as temp:
            root = Path(temp)
            counts_before = _counts(engine)
            external_before = _external_state(engine)
            database_dump = root / DATABASE_NAME
            dump_database(database_url, database_dump, dump_command=dump_command)
            files_root = root / PRIVATE_FILES_NAME
            # 保留链接形态交给 manifest 拒绝，避免 copytree 解引用后把外部内容打包。
            shutil.copytree(private_dir, files_root, symlinks=True)
            files = build_file_manifest(files_root)
            counts_after = _counts(engine)
            external_after = _external_state(engine)
            if counts_before != counts_after or external_before != external_after:
                raise BackupError("source state changed during backup")
            source = make_url(database_url)
            manifest = {
                "format_version": 1,
                "created_at": datetime.now(UTC).isoformat(),
                "source_database": source.database,
                "migration_revision": _migration_revision(engine),
                "database": {
                    "size": database_dump.stat().st_size,
                    "sha256": sha256_file(database_dump),
                },
                "files": [asdict(entry) for entry in files],
                "table_counts": counts_after,
                "external_state": external_after,
            }
            engine.dispose()
            _write_manifest(root, manifest)
            plain_archive = root.parent / f"{root.name}-snapshot.tar.gz"
            create_archive(root, plain_archive)
            try:
                encrypt_archive(plain_archive, partial_output, passphrase)
                os.chmod(partial_output, 0o600)
                os.replace(partial_output, output)
            finally:
                plain_archive.unlink(missing_ok=True)
        return manifest
    finally:
        partial_output.unlink(missing_ok=True)
        if engine is not None:
            engine.dispose()
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)


def _migration_revision(engine) -> str | None:
    if "alembic_version" not in set(inspect(engine).get_table_names()):
        return None
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()


class _RestoreStepError(ValueError):
    """Named restore step failure mapped to the frozen ops_restore error codes."""

    def __init__(self, code: str, failure_point: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.failure_point = failure_point
        self.manifest: dict[str, Any] | None = None


@dataclass(frozen=True)
class _RestoreOutcome:
    manifest: dict[str, Any]
    restored_counts: dict[str, int]
    restored_external_state: dict[str, dict[str, int]]
    restored_revision: str | None
    archive_sha256: str
    archive_size: int
    files_count: int
    files_manifest_sha256: str


def _files_manifest_sha256(entries: list[FileEntry]) -> str:
    payload = json.dumps(
        [asdict(entry) for entry in entries],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def restore(
    *,
    encrypted: Path,
    target_url: str,
    private_dir: Path,
    passphrase: str,
    mysql_command: list[str],
    workers_stopped: bool,
    record_job: bool = False,
    control_url: str | None = None,
    evidence_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Restore and verify a snapshot; optionally record an `ops_restore` Job."""

    target_db = _ensure_test_database(
        make_url(target_url),
        field="restore database",
    )
    if not record_job:
        try:
            return _restore_impl(
                encrypted=encrypted,
                target_url=target_url,
                target_db=target_db,
                private_dir=private_dir,
                passphrase=passphrase,
                mysql_command=mysql_command,
                workers_stopped=workers_stopped,
                mark=lambda _name: None,
            ).manifest
        except _RestoreStepError as exc:
            raise BackupError(str(exc)) from exc

    if not control_url:
        raise BackupError("control database URL is required to record the restore job")
    control_db = _ensure_test_database(
        make_url(control_url),
        field="control database",
    )
    root = restore_job.evidence_root(evidence_dir)
    started = restore_job.utcnow()
    job_id = restore_job.create_running_job(
        control_url,
        target_db,
        started_at=started,
    )
    checks = {name: False for name in restore_job.RESTORE_CHECKS}
    checks["target_is_test"] = True
    checks["control_is_test"] = True
    evidence_state: dict[str, Any] = {
        "source": {"database": None, "migration_revision": None},
        "target": {"database": target_db, "migration_revision": None},
        "control_database": control_db,
        "archive": {"sha256": None, "size_bytes": 0},
        "database_dump": {"sha256": None, "size_bytes": 0},
        "files": {"count": 0, "manifest_sha256": None},
        "table_counts": {},
        "external_state_match": False,
        "worker_stop": {"confirmed": False, "confirmed_at": None},
    }

    def _evidence(
        verdict: str | None,
        finished_at: datetime | None,
        failure_point: str | None,
    ) -> dict[str, Any]:
        return restore_job.build_evidence(
            job_id=job_id,
            verdict=verdict,
            started_at=started,
            finished_at=finished_at,
            checks=checks,
            failure_point=failure_point,
            **evidence_state,
        )

    # running 的部分证据让被杀进程仍留下目标库名；终态会原子替换它。
    restore_job.write_evidence(
        root,
        _evidence(None, None, None),
        overwrite=True,
    )
    try:
        outcome = _restore_impl(
            encrypted=encrypted,
            target_url=target_url,
            target_db=target_db,
            private_dir=private_dir,
            passphrase=passphrase,
            mysql_command=mysql_command,
            workers_stopped=workers_stopped,
            mark=lambda name: checks.__setitem__(name, True),
        )
    except _RestoreStepError as exc:
        if exc.manifest is not None:
            _fill_evidence(evidence_state, exc.manifest)
        restore_job.finish_job(
            control_url,
            job_id,
            status="failed",
            error_code=exc.code,
            checks=checks,
        )
        restore_job.write_evidence(
            root,
            _evidence("failed", restore_job.utcnow(), exc.failure_point),
            overwrite=True,
        )
        raise BackupError(str(exc)) from exc

    evidence_state.update(
        {
            "worker_stop": {
                "confirmed": True,
                "confirmed_at": restore_job._iso(started),
            },
            "source": {
                "database": outcome.manifest.get("source_database"),
                "migration_revision": outcome.manifest.get("migration_revision"),
            },
            "target": {
                "database": target_db,
                "migration_revision": outcome.restored_revision,
            },
            "archive": {
                "sha256": outcome.archive_sha256,
                "size_bytes": outcome.archive_size,
            },
            "database_dump": {
                "sha256": outcome.manifest.get("database", {}).get("sha256"),
                "size_bytes": outcome.manifest.get("database", {}).get("size", 0),
            },
            "files": {
                "count": outcome.files_count,
                "manifest_sha256": outcome.files_manifest_sha256,
            },
            "table_counts": outcome.restored_counts,
            "external_state_match": True,
        }
    )
    restore_job.finish_job(
        control_url,
        job_id,
        status="succeeded",
        error_code=None,
        checks=checks,
    )
    restore_job.write_evidence(
        root,
        _evidence("succeeded", restore_job.utcnow(), None),
        overwrite=True,
    )
    return outcome.manifest


def _fill_evidence(
    evidence_state: dict[str, Any],
    manifest: dict[str, Any],
) -> None:
    """Evidence fields the manifest already fixes when a later step fails."""

    evidence_state["source"] = {
        "database": manifest.get("source_database"),
        "migration_revision": manifest.get("migration_revision"),
    }
    evidence_state["database_dump"] = {
        "sha256": manifest.get("database", {}).get("sha256"),
        "size_bytes": manifest.get("database", {}).get("size", 0),
    }


def _restore_impl(
    *,
    encrypted: Path,
    target_url: str,
    target_db: str,
    private_dir: Path,
    passphrase: str,
    mysql_command: list[str],
    workers_stopped: bool,
    mark: Any,
) -> _RestoreOutcome:
    target = make_url(target_url)
    if not workers_stopped:
        raise _RestoreStepError(
            "OPS_RESTORE_WORKERS_RUNNING",
            "workers_stopped",
            "restore requires explicit worker shutdown confirmation",
        )
    mark("workers_stopped")
    if private_dir.exists() and any(private_dir.iterdir()):
        raise _RestoreStepError(
            "OPS_RESTORE_PRIVATE_DIR_NOT_EMPTY",
            "private_dir_empty",
            "restore private directory must be empty or absent",
        )
    mark("private_dir_empty")
    exists = int(
        _mysql_query(
            target,
            mysql_command,
            "SELECT COUNT(*) FROM information_schema.SCHEMATA "
            f"WHERE SCHEMA_NAME='{target_db}'",
            "mysql",
        )[0][0]
    )
    if exists:
        raise _RestoreStepError(
            "OPS_RESTORE_TARGET_EXISTS",
            "target_absent",
            "restore target database already exists",
        )
    mark("target_absent")
    archive_sha256 = sha256_file(encrypted)
    archive_size = encrypted.stat().st_size

    with tempfile.TemporaryDirectory(prefix="wa-t14a-restore-") as temp:
        root = Path(temp)
        plain_archive = root / "snapshot.tar.gz"
        try:
            decrypt_archive(encrypted, plain_archive, passphrase)
            extracted = root / "extracted"
            safe_extract_archive(plain_archive, extracted)
            manifest = load_manifest(extracted)
        except BackupError as exc:
            raise _RestoreStepError(
                "OPS_RESTORE_ARCHIVE_INVALID",
                "archive_hash",
                str(exc),
            ) from exc
        mark("archive_hash")
        files_root = extracted / PRIVATE_FILES_NAME
        entries = [FileEntry(**entry) for entry in manifest["files"]]
        dump = extracted / DATABASE_NAME
        try:
            verify_file_manifest(files_root, entries)
        except BackupError as exc:
            raise _RestoreStepError(
                "OPS_RESTORE_HASH_MISMATCH",
                "file_manifest",
                str(exc),
            ) from exc
        mark("file_manifest")
        if (
            dump.stat().st_size != manifest["database"]["size"]
            or sha256_file(dump) != manifest["database"]["sha256"]
        ):
            raise _RestoreStepError(
                "OPS_RESTORE_HASH_MISMATCH",
                "dump_hash",
                "database dump hash mismatch",
            )
        mark("dump_hash")

        _mysql_execute(
            target,
            mysql_command,
            f"CREATE DATABASE `{target_db}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci",
            "mysql",
        )
        try:
            import_database(target_url, dump, mysql_command=mysql_command)
            restored_counts = _restored_counts(
                target,
                mysql_command,
                target_db,
            )
            if restored_counts != manifest["table_counts"]:
                raise _RestoreStepError(
                    "OPS_RESTORE_COUNTS_MISMATCH",
                    "table_counts",
                    "restored table counts differ from manifest",
                )
            mark("table_counts")
            restored_external_state = _restored_external_state(
                target,
                mysql_command,
                target_db,
            )
            if restored_external_state != manifest["external_state"]:
                raise _RestoreStepError(
                    "OPS_RESTORE_STATE_MISMATCH",
                    "external_state",
                    "restored external state differs from manifest",
                )
            mark("external_state")
            restored_revision = _restored_revision(
                target,
                mysql_command,
                target_db,
            )
            if restored_revision != manifest["migration_revision"]:
                raise _RestoreStepError(
                    "OPS_RESTORE_REVISION_MISMATCH",
                    "migration_revision",
                    "restored migration revision differs from manifest",
                )
            mark("migration_revision")
            staged_files = root / "ready-private-files"
            shutil.copytree(files_root, staged_files)
            try:
                verify_file_manifest(staged_files, entries)
            except BackupError as exc:
                raise _RestoreStepError(
                    "OPS_RESTORE_HASH_MISMATCH",
                    "file_manifest",
                    str(exc),
                ) from exc
            private_dir.parent.mkdir(parents=True, exist_ok=True)
            staged_files.replace(private_dir)
        except _RestoreStepError as exc:
            exc.manifest = manifest  # type: ignore[attr-defined]
            _mysql_execute(
                target,
                mysql_command,
                f"DROP DATABASE IF EXISTS `{target_db}`",
                "mysql",
            )
            raise
        except Exception as exc:
            _mysql_execute(
                target,
                mysql_command,
                f"DROP DATABASE IF EXISTS `{target_db}`",
                "mysql",
            )
            raise _RestoreStepError(
                "OPS_RESTORE_IMPORT_FAILED",
                "import",
                str(exc),
            ) from exc
    return _RestoreOutcome(
        manifest=manifest,
        restored_counts=restored_counts,
        restored_external_state=restored_external_state,
        restored_revision=restored_revision,
        archive_sha256=archive_sha256,
        archive_size=archive_size,
        files_count=len(entries),
        files_manifest_sha256=_files_manifest_sha256(entries),
    )


def _derive_target_url(control_url: str, database: str) -> str:
    return make_url(control_url).set(database=database).render_as_string(
        hide_password=False
    )


def verify_restore(
    *,
    job_id: str,
    control_url: str,
    evidence_dir: str | Path | None,
    mysql_command: list[str],
    target_url: str | None = None,
    private_dir: Path | None = None,
) -> dict[str, Any]:
    """Independently re-check the restored target; never trusts a log line."""

    job = restore_job.get_job(control_url, job_id)
    if job is None:
        raise BackupError("ops_restore job not found")
    if job.kind != restore_job.OPS_RESTORE_KIND:
        raise BackupError("platform job is not an ops_restore job")

    root = restore_job.evidence_root(evidence_dir)
    now = restore_job.utcnow()
    if job.status == "running":
        if job.lease_until is not None and job.lease_until > now:
            return {
                "job_id": job_id,
                "status": "running",
                "verified": False,
                "verdict": "running",
                "reasons": ["lease still active; restore may still be running"],
            }
        partial = restore_job.read_evidence(root, job_id) or {}
        target = partial.get("target") or {}
        empty_checks = {name: False for name in restore_job.RESTORE_CHECKS}
        restore_job.finish_job(
            control_url,
            job_id,
            status="failed",
            error_code="OPS_RESTORE_LEASE_EXPIRED",
            checks=empty_checks,
            finished_at=now,
        )
        collapsed = restore_job.build_evidence(
            job_id=job_id,
            verdict="failed",
            started_at=job.created_at,
            finished_at=now,
            source=partial.get("source") or {},
            target=target,
            control_database=str(partial.get("control_database") or ""),
            archive=partial.get("archive") or {},
            database_dump=partial.get("database_dump") or {},
            files=partial.get("files") or {},
            table_counts=partial.get("table_counts") or {},
            external_state_match=False,
            worker_stop=partial.get("worker_stop") or {"confirmed": False},
            checks=empty_checks,
            failure_point="lease_expired",
        )
        restore_job.write_evidence(root, collapsed, overwrite=True)
        return {
            "job_id": job_id,
            "status": "failed",
            "verified": False,
            "verdict": "failed",
            "error_code": "OPS_RESTORE_LEASE_EXPIRED",
            "failure_point": "lease_expired",
            "reasons": ["running lease expired; collapsed to failed"],
        }

    evidence = restore_job.read_evidence(root, job_id)
    if evidence is None:
        return {
            "job_id": job_id,
            "status": job.status,
            "verified": False,
            "verdict": None,
            "reasons": ["evidence file missing, oversized or invalid"],
        }

    reasons: list[str] = []
    if evidence.get("verdict") != "succeeded":
        reasons.append(f"evidence verdict is {evidence.get('verdict')!r}")
    if job.status != "succeeded":
        reasons.append(f"job status is {job.status!r}")
    if job.error_code is not None:
        reasons.append(f"job error_code is {job.error_code!r}")
    if not (
        job.processed == len(restore_job.RESTORE_CHECKS)
        and job.succeeded == job.processed
        and job.failed == 0
    ):
        reasons.append(
            "job counts are not processed=succeeded=len(checks), failed=0"
        )
    failed_checks = [
        item["name"] for item in evidence["checks"] if not item["ok"]
    ]
    if failed_checks:
        reasons.append(f"evidence checks not ok: {failed_checks}")

    recomputed: dict[str, Any] = {}
    target_database = (evidence.get("target") or {}).get("database")
    if not target_database:
        reasons.append("evidence has no target database")
    else:
        resolved_target = target_url or _derive_target_url(
            control_url,
            str(target_database),
        )
        target = make_url(resolved_target)
        exists = int(
            _mysql_query(
                target,
                mysql_command,
                "SELECT COUNT(*) FROM information_schema.SCHEMATA "
                f"WHERE SCHEMA_NAME='{target_database}'",
                "mysql",
            )[0][0]
        )
        if not exists:
            reasons.append("target database is missing")
        else:
            counts = _restored_counts(target, mysql_command, str(target_database))
            revision = _restored_revision(
                target,
                mysql_command,
                str(target_database),
            )
            external = _restored_external_state(
                target,
                mysql_command,
                str(target_database),
            )
            recomputed = {
                "table_counts": counts,
                "migration_revision": revision,
                "external_state": external,
            }
            if counts != evidence.get("table_counts"):
                reasons.append("recomputed table counts differ from evidence")
            if revision != (evidence.get("target") or {}).get("migration_revision"):
                reasons.append("recomputed migration revision differs from evidence")
            if not evidence.get("external_state_match"):
                reasons.append("restore did not record a matching external state")
            for table, by_status in external.items():
                expected = (evidence.get("table_counts") or {}).get(table)
                if expected is not None and sum(by_status.values()) != expected:
                    reasons.append(
                        f"external state totals differ for {table}"
                    )

    expected_files = evidence.get("files") or {}
    if int(expected_files.get("count") or 0) > 0:
        if private_dir is None:
            reasons.append(
                "private dir is required to re-check restored file hashes"
            )
        else:
            entries = build_file_manifest(private_dir)
            recomputed["files"] = {
                "count": len(entries),
                "manifest_sha256": _files_manifest_sha256(entries),
            }
            if len(entries) != int(expected_files.get("count") or 0) or (
                _files_manifest_sha256(entries)
                != expected_files.get("manifest_sha256")
            ):
                reasons.append("recomputed private file manifest differs from evidence")

    return {
        "job_id": job_id,
        "status": job.status,
        "verified": not reasons,
        "verdict": evidence.get("verdict"),
        "recomputed": recomputed,
        "reasons": reasons,
    }


def _mysql_query(
    url: URL,
    mysql_command: list[str],
    sql: str,
    database: str,
) -> list[list[str]]:
    command = [
        *mysql_command,
        "--host",
        url.host or "127.0.0.1",
        "--port",
        str(url.port or 3306),
        "--user",
        url.username or "",
        "--database",
        database,
        "--batch",
        "--skip-column-names",
        "--execute",
        sql,
    ]
    completed = subprocess.run(
        command,
        shell=False,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "MYSQL_PWD": url.password or ""},
    )
    if completed.returncode != 0:
        raise BackupError(
            f"mysql query failed: {completed.stderr.strip()[:500]}"
        )
    return [
        line.split("\t")
        for line in completed.stdout.splitlines()
        if line
    ]


def _mysql_execute(
    url: URL,
    mysql_command: list[str],
    sql: str,
    database: str,
) -> None:
    _mysql_query(url, mysql_command, sql, database)


def _restored_counts(
    url: URL,
    mysql_command: list[str],
    database: str,
) -> dict[str, int]:
    tables = {
        row[0]
        for row in _mysql_query(
            url,
            mysql_command,
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            f"WHERE TABLE_SCHEMA='{database}'",
            "mysql",
        )
    }
    return {
        table: int(
            _mysql_query(
                url,
                mysql_command,
                f"SELECT COUNT(*) FROM `{table}`",
                database,
            )[0][0]
        )
        for table in _TABLE_COUNTS
        if table in tables
    }


def _restored_external_state(
    url: URL,
    mysql_command: list[str],
    database: str,
) -> dict[str, dict[str, int]]:
    available = {
        row[0]
        for row in _mysql_query(
            url,
            mysql_command,
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            f"WHERE TABLE_SCHEMA='{database}'",
            "mysql",
        )
    }
    result: dict[str, dict[str, int]] = {}
    for table in ("notification_deliveries", "messages", "job_runs"):
        if table not in available:
            continue
        rows = _mysql_query(
            url,
            mysql_command,
            f"SELECT status,COUNT(*) FROM `{table}` GROUP BY status",
            database,
        )
        result[table] = {_state_key(row[0]): int(row[1]) for row in rows}
    return result


def _restored_revision(
    url: URL,
    mysql_command: list[str],
    database: str,
) -> str | None:
    rows = _mysql_query(
        url,
        mysql_command,
        "SELECT version_num FROM alembic_version",
        database,
    )
    return rows[0][0] if rows else None
