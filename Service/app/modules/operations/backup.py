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


def restore(
    *,
    encrypted: Path,
    target_url: str,
    private_dir: Path,
    passphrase: str,
    mysql_command: list[str],
    workers_stopped: bool,
) -> dict[str, Any]:
    _require_workers_stopped(workers_stopped)
    target = make_url(target_url)
    target_db = _ensure_test_database(target, field="restore database")
    if private_dir.exists() and any(private_dir.iterdir()):
        raise BackupError("restore private directory must be empty or absent")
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
        raise BackupError("restore target database already exists")

    with tempfile.TemporaryDirectory(prefix="wa-t14a-restore-") as temp:
        root = Path(temp)
        plain_archive = root / "snapshot.tar.gz"
        decrypt_archive(encrypted, plain_archive, passphrase)
        extracted = root / "extracted"
        safe_extract_archive(plain_archive, extracted)
        manifest = load_manifest(extracted)
        files_root = extracted / PRIVATE_FILES_NAME
        entries = [FileEntry(**entry) for entry in manifest["files"]]
        verify_file_manifest(files_root, entries)
        dump = extracted / DATABASE_NAME
        if (
            dump.stat().st_size != manifest["database"]["size"]
            or sha256_file(dump) != manifest["database"]["sha256"]
        ):
            raise BackupError("database dump hash mismatch")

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
                raise BackupError("restored table counts differ from manifest")
            if (
                _restored_external_state(target, mysql_command, target_db)
                != manifest["external_state"]
            ):
                raise BackupError("restored external state differs from manifest")
            if (
                _restored_revision(target, mysql_command, target_db)
                != manifest["migration_revision"]
            ):
                raise BackupError("restored migration revision differs from manifest")
            staged_files = root / "ready-private-files"
            shutil.copytree(files_root, staged_files)
            verify_file_manifest(staged_files, entries)
            private_dir.parent.mkdir(parents=True, exist_ok=True)
            staged_files.replace(private_dir)
        except Exception:
            _mysql_execute(
                target,
                mysql_command,
                f"DROP DATABASE IF EXISTS `{target_db}`",
                "mysql",
            )
            raise
    return manifest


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
