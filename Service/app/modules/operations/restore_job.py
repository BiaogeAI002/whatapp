"""F21.02-J: ops_restore platform Job registration and machine-readable evidence.

本模块只做三件事：在控制库 `platform_job_runs` 登记一行 `kind="ops_restore"`、
把冻结的 11 项检查与证据写进 `<evidence_dir>/<job_id>.json`、以及在只读 API 侧
安全地读回证据（缺失/超限/job_id 不符/非法一律 None，不 500）。

不新增表/列；证据文件原子写入，终态证据不被覆盖。
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.modules.platform_jobs.models import PlatformJobRun

OPS_RESTORE_KIND = "ops_restore"
OPS_RESTORE_RESOURCE_TYPE = "ops_restore_target"
# 固定命名空间：resource_id=UUIDv5(命名空间, 目标库名)，同一目标库总映射到同一资源。
OPS_RESTORE_NAMESPACE = uuid.UUID("0f0d4b0e-6a52-4a5f-9c5e-2b6f3a7d1c88")
# 无常驻成员的运维主体；platform_job_runs.initiator_type 已允许 system。
SYSTEM_INITIATOR_ID = "00000000-0000-0000-0000-000000000000"
LEASE_SECONDS = 30 * 60
EVIDENCE_MAX_BYTES = 1024 * 1024
EVIDENCE_FORMAT_VERSION = 1
DEFAULT_EVIDENCE_DIR = "runtime/ops-restore-evidence"

RESTORE_CHECKS: tuple[str, ...] = (
    "target_is_test",
    "control_is_test",
    "workers_stopped",
    "target_absent",
    "private_dir_empty",
    "archive_hash",
    "dump_hash",
    "file_manifest",
    "table_counts",
    "external_state",
    "migration_revision",
)

RESTORE_ERROR_CODES = frozenset(
    {
        "OPS_RESTORE_TARGET_NOT_TEST",
        "OPS_RESTORE_WORKERS_RUNNING",
        "OPS_RESTORE_TARGET_EXISTS",
        "OPS_RESTORE_PRIVATE_DIR_NOT_EMPTY",
        "OPS_RESTORE_ARCHIVE_INVALID",
        "OPS_RESTORE_HASH_MISMATCH",
        "OPS_RESTORE_COUNTS_MISMATCH",
        "OPS_RESTORE_STATE_MISMATCH",
        "OPS_RESTORE_REVISION_MISMATCH",
        "OPS_RESTORE_IMPORT_FAILED",
        "OPS_RESTORE_LEASE_EXPIRED",
    }
)


class RestoreJobError(ValueError):
    """Job registration/evidence I/O failed (operator-facing)."""


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC).isoformat()


def target_resource_id(database: str) -> str:
    return str(uuid.uuid5(OPS_RESTORE_NAMESPACE, database))


def _engine(control_url: str):
    return create_engine(control_url, pool_pre_ping=True)


def create_running_job(
    control_url: str,
    target_database: str,
    *,
    started_at: datetime | None = None,
) -> str:
    """Import 前登记 running Job；失败即抛，调用方据此判定“零写入”。"""

    now = started_at or utcnow()
    job_id = str(uuid.uuid4())
    engine = _engine(control_url)
    try:
        with Session(engine) as session:
            session.add(
                PlatformJobRun(
                    id=job_id,
                    kind=OPS_RESTORE_KIND,
                    resource_type=OPS_RESTORE_RESOURCE_TYPE,
                    resource_id=target_resource_id(target_database),
                    initiator_type="system",
                    initiator_id=SYSTEM_INITIATOR_ID,
                    expected_resource_version=1,
                    processed=0,
                    succeeded=0,
                    failed=0,
                    status="running",
                    attempt=1,
                    lease_until=now + timedelta(seconds=LEASE_SECONDS),
                    lease_generation=1,
                    next_retry_at=None,
                    error_code=None,
                    created_at=now,
                    updated_at=now,
                    version=1,
                )
            )
            session.commit()
    finally:
        engine.dispose()
    return job_id


def _check_counts(checks: dict[str, bool]) -> tuple[int, int, int]:
    processed = len(RESTORE_CHECKS)
    succeeded = sum(1 for name in RESTORE_CHECKS if checks.get(name))
    return processed, succeeded, processed - succeeded


def finish_job(
    control_url: str,
    job_id: str,
    *,
    status: str,
    error_code: str | None,
    checks: dict[str, bool],
    finished_at: datetime | None = None,
) -> None:
    """同一行写终态并清租约；本 kind 不会写 cancelled。"""

    if status not in {"succeeded", "failed"}:
        raise RestoreJobError("ops_restore 终态只能是 succeeded/failed")
    if error_code is not None and error_code not in RESTORE_ERROR_CODES:
        raise RestoreJobError(f"未知 ops_restore 错误码: {error_code}")
    now = finished_at or utcnow()
    processed, succeeded, failed = _check_counts(checks)
    engine = _engine(control_url)
    try:
        with Session(engine) as session:
            row = session.get(PlatformJobRun, job_id)
            if row is None:
                raise RestoreJobError("ops_restore Job 行不存在")
            row.status = status
            row.error_code = error_code
            row.processed = processed
            row.succeeded = succeeded
            row.failed = failed
            row.lease_until = None
            row.next_retry_at = None
            row.updated_at = now
            session.commit()
    finally:
        engine.dispose()


def get_job(control_url: str, job_id: str) -> PlatformJobRun | None:
    engine = _engine(control_url)
    try:
        with Session(engine) as session:
            return session.get(PlatformJobRun, job_id)
    finally:
        engine.dispose()


def evidence_path(evidence_dir: str | Path, job_id: str) -> Path:
    return Path(evidence_dir) / f"{job_id}.json"


def evidence_root(evidence_dir: str | Path | None = None) -> Path:
    if evidence_dir is not None:
        return Path(evidence_dir)
    configured = os.environ.get("OPS_RESTORE_EVIDENCE_DIR") or DEFAULT_EVIDENCE_DIR
    return Path(configured)


def build_evidence(
    *,
    job_id: str,
    verdict: str | None,
    started_at: datetime | None,
    finished_at: datetime | None,
    source: dict[str, Any],
    target: dict[str, Any],
    control_database: str,
    archive: dict[str, Any],
    database_dump: dict[str, Any],
    files: dict[str, Any],
    table_counts: dict[str, int],
    external_state_match: bool,
    worker_stop: dict[str, Any],
    checks: dict[str, bool],
    failure_point: str | None,
) -> dict[str, Any]:
    return {
        "format_version": EVIDENCE_FORMAT_VERSION,
        "job_id": job_id,
        "verdict": verdict,
        "started_at": _iso(started_at),
        "finished_at": _iso(finished_at),
        "source": {
            "database": source.get("database"),
            "migration_revision": source.get("migration_revision"),
        },
        "target": {
            "database": target.get("database"),
            "migration_revision": target.get("migration_revision"),
        },
        "control_database": control_database,
        "archive": {
            "sha256": archive.get("sha256"),
            "size_bytes": int(archive.get("size_bytes") or 0),
        },
        "database_dump": {
            "sha256": database_dump.get("sha256"),
            "size_bytes": int(database_dump.get("size_bytes") or 0),
        },
        "files": {
            "count": int(files.get("count") or 0),
            "manifest_sha256": files.get("manifest_sha256"),
        },
        "table_counts": {str(key): int(value) for key, value in table_counts.items()},
        "external_state_match": bool(external_state_match),
        "worker_stop": {
            "confirmed": bool(worker_stop.get("confirmed")),
            "confirmed_at": worker_stop.get("confirmed_at"),
        },
        "checks": [
            {"name": name, "ok": bool(checks.get(name))}
            for name in RESTORE_CHECKS
        ],
        "failure_point": failure_point,
    }


def write_evidence(
    evidence_dir: str | Path,
    evidence: dict[str, Any],
    *,
    overwrite: bool = False,
) -> Path:
    """原子写；终态证据已存在时拒绝覆盖（running 的部分证据可被终态替换）。"""

    path = evidence_path(evidence_dir, str(evidence["job_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(evidence, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode("utf-8")
    if path.exists() and not overwrite:
        raise RestoreJobError("终态证据已存在，不允许覆盖")
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return path


def read_evidence(
    evidence_dir: str | Path | None,
    job_id: str,
) -> dict[str, Any] | None:
    """只读解析：缺失、超 1 MiB、job_id 不符或 schema 非法都返回 None。"""

    try:
        path = evidence_path(evidence_root(evidence_dir), job_id)
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > EVIDENCE_MAX_BYTES:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("format_version") != EVIDENCE_FORMAT_VERSION:
        return None
    if str(data.get("job_id")) != job_id:
        return None
    if data.get("verdict") not in (None, "succeeded", "failed"):
        return None
    checks = data.get("checks")
    if not isinstance(checks, list) or len(checks) != len(RESTORE_CHECKS):
        return None
    for item in checks:
        if not isinstance(item, dict):
            return None
        if item.get("name") not in RESTORE_CHECKS:
            return None
        if not isinstance(item.get("ok"), bool):
            return None
    for key in ("source", "target", "archive", "database_dump", "files", "worker_stop"):
        if not isinstance(data.get(key), dict):
            return None
    if not isinstance(data.get("table_counts"), dict):
        return None
    if not isinstance(data.get("external_state_match"), bool):
        return None
    if data.get("failure_point") is not None and not isinstance(
        data.get("failure_point"), str
    ):
        return None
    return data
