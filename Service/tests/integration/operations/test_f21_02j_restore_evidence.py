"""AC21.03: ops_restore Job + machine-readable evidence, and independent re-check."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.modules.operations import restore_job
from app.modules.operations.backup import (
    BackupError,
    FileEntry,
    create_archive,
    encrypt_archive,
    restore,
    sha256_file,
    verify_restore,
)
from app.modules.platform_jobs.models import PlatformJobRun

REPO_ROOT = Path(__file__).resolve().parents[4]
OPERATIONS_DIR = Path(__file__).resolve().parent
MYSQL_SHIM = [sys.executable, str(OPERATIONS_DIR / "mysql_cli_shim.py")]
MYSQL_SHIM_TEXT = f"{sys.executable} {OPERATIONS_DIR / 'mysql_cli_shim.py'}"
PASSPHRASE = "f21-02j-test-passphrase"


def _run_cli(
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT / "Service"),
        "TMPDIR": "/var/tmp",
        **(extra_env or {}),
    }
    return subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "Service/scripts/backup_restore.py"),
            *args,
        ],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )


def _job_row(db_engine, job_id: str) -> PlatformJobRun:
    with Session(db_engine) as session:
        row = session.get(PlatformJobRun, job_id)
        assert row is not None
        return row


def _ops_restore_jobs(db_engine, target_name: str) -> list[PlatformJobRun]:
    resource_id = restore_job.target_resource_id(target_name)
    with Session(db_engine) as session:
        return list(
            session.execute(
                select(PlatformJobRun)
                .where(
                    PlatformJobRun.kind == restore_job.OPS_RESTORE_KIND,
                    PlatformJobRun.resource_id == resource_id,
                )
                .order_by(PlatformJobRun.created_at)
            ).scalars()
        )


def _create_partial_target(db_engine, target_name: str) -> None:
    with db_engine.connect() as connection:
        connection.exec_driver_sql(f"CREATE DATABASE `{target_name}`")
        connection.exec_driver_sql(
            f"CREATE TABLE `{target_name}`.marker (id INT PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            f"INSERT INTO `{target_name}`.marker VALUES (1)"
        )
        connection.commit()


def _database_exists(db_engine, name: str) -> bool:
    with db_engine.connect() as connection:
        return bool(
            connection.exec_driver_sql(
                "SELECT COUNT(*) FROM information_schema.SCHEMATA "
                f"WHERE SCHEMA_NAME='{name}'"
            ).scalar_one()
        )


def _target_tables(db_engine, name: str) -> list[str]:
    with db_engine.connect() as connection:
        return list(
            connection.exec_driver_sql(
                "SELECT table_name FROM information_schema.tables "
                f"WHERE table_schema='{name}'"
            ).scalars()
        )


def _corrupt_archive(tmp_path: Path) -> Path:
    """A structurally valid snapshot whose dump cannot be imported."""

    root = tmp_path / "corrupt-snapshot"
    (root / "private-files").mkdir(parents=True)
    (root / "private-files" / "a.txt").write_text("alpha", encoding="utf-8")
    entry = FileEntry(
        path="a.txt",
        size=(root / "private-files" / "a.txt").stat().st_size,
        sha256=sha256_file(root / "private-files" / "a.txt"),
    )
    dump = root / "database.sql"
    dump.write_text("THIS IS NOT VALID SQL;", encoding="utf-8")
    manifest = {
        "format_version": 1,
        "source_database": "corrupt_source_test",
        "migration_revision": None,
        "database": {"size": dump.stat().st_size, "sha256": sha256_file(dump)},
        "files": [asdict(entry)],
        "table_counts": {},
        "external_state": {},
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    archive = tmp_path / "corrupt.tar.gz"
    create_archive(root, archive)
    encrypted = tmp_path / "corrupt.waenc"
    encrypt_archive(archive, encrypted, PASSPHRASE)
    return encrypted


def test_recorded_restore_writes_frozen_job_evidence_and_verify_recomputes(
    db_engine,
    unique_target,
    snapshot,
    evidence_dir,
    control_url,
    tmp_path,
):
    target_name, target_url = unique_target
    restored_private = tmp_path / "restored-private"

    manifest = restore(
        encrypted=snapshot["encrypted"],
        target_url=target_url,
        private_dir=restored_private,
        passphrase=snapshot["passphrase"],
        mysql_command=MYSQL_SHIM,
        workers_stopped=True,
        record_job=True,
        control_url=control_url,
        evidence_dir=evidence_dir,
    )
    assert manifest["source_database"] == make_url(control_url).database

    jobs = _ops_restore_jobs(db_engine, target_name)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.status == "succeeded"
    assert job.error_code is None
    assert job.initiator_type == "system"
    assert job.initiator_id == restore_job.SYSTEM_INITIATOR_ID
    assert job.resource_type == "ops_restore_target"
    assert job.resource_id == restore_job.target_resource_id(target_name)
    assert job.resource_id == str(
        uuid.uuid5(restore_job.OPS_RESTORE_NAMESPACE, target_name)
    )
    assert job.expected_resource_version == 1
    assert job.attempt == 1
    assert job.lease_generation == 1
    assert job.lease_until is None
    assert job.processed == len(restore_job.RESTORE_CHECKS) == 11
    assert job.succeeded == job.processed
    assert job.failed == 0

    evidence = restore_job.read_evidence(evidence_dir, job.id)
    assert evidence is not None
    assert evidence["format_version"] == 1
    assert evidence["job_id"] == job.id
    assert evidence["verdict"] == "succeeded"
    assert evidence["failure_point"] is None
    assert [item["name"] for item in evidence["checks"]] == list(
        restore_job.RESTORE_CHECKS
    )
    assert all(item["ok"] for item in evidence["checks"])
    assert evidence["source"]["database"] == make_url(control_url).database
    assert evidence["source"]["migration_revision"] == manifest["migration_revision"]
    assert evidence["target"]["database"] == target_name
    assert evidence["target"]["migration_revision"] == manifest["migration_revision"]
    assert evidence["control_database"] == make_url(control_url).database
    assert evidence["archive"]["sha256"] == sha256_file(snapshot["encrypted"])
    assert evidence["archive"]["size_bytes"] == snapshot["encrypted"].stat().st_size
    assert evidence["database_dump"] == {
        "sha256": manifest["database"]["sha256"],
        "size_bytes": manifest["database"]["size"],
    }
    assert evidence["files"]["count"] == 1
    assert evidence["table_counts"]["tenants"] == manifest["table_counts"]["tenants"]
    assert evidence["external_state_match"] is True
    assert evidence["worker_stop"]["confirmed"] is True
    assert evidence["worker_stop"]["confirmed_at"] is not None
    assert sorted(path.name for path in evidence_dir.iterdir()) == [f"{job.id}.json"]
    assert not list(evidence_dir.glob(".*tmp"))

    # 不传 target_url：复核命令从控制库 URL + 证据里的目标库名派生，且密码不打码。
    verified = verify_restore(
        job_id=job.id,
        control_url=control_url,
        evidence_dir=evidence_dir,
        mysql_command=MYSQL_SHIM,
        private_dir=restored_private,
    )
    assert verified["verified"] is True, verified
    assert verified["verdict"] == "succeeded"
    assert verified["recomputed"]["table_counts"]["tenants"] >= 1

    cli_ok = _run_cli(
        "restore-verify",
        "--job-id",
        job.id,
        "--control-url",
        control_url,
        "--target-url",
        target_url,
        "--private-dir",
        str(restored_private),
        "--mysql-command",
        MYSQL_SHIM_TEXT,
        "--evidence-dir",
        str(evidence_dir),
    )
    assert cli_ok.returncode == 0, cli_ok.stdout + cli_ok.stderr
    assert json.loads(cli_ok.stdout)["verified"] is True

    # 篡改目标库后，复核必须从目标重算并失败——不能只读回证据里的数字。
    with db_engine.connect() as connection:
        connection.exec_driver_sql(f"DELETE FROM `{target_name}`.tenants")
        connection.commit()
    failed = verify_restore(
        job_id=job.id,
        control_url=control_url,
        evidence_dir=evidence_dir,
        mysql_command=MYSQL_SHIM,
        private_dir=restored_private,
    )
    assert failed["verified"] is False
    assert any("table counts" in reason for reason in failed["reasons"])
    cli_bad = _run_cli(
        "restore-verify",
        "--job-id",
        job.id,
        "--control-url",
        control_url,
        "--target-url",
        target_url,
        "--private-dir",
        str(restored_private),
        "--mysql-command",
        MYSQL_SHIM_TEXT,
        "--evidence-dir",
        str(evidence_dir),
    )
    assert cli_bad.returncode == 1, cli_bad.stdout + cli_bad.stderr

    # 证据被截断/超限/改 job_id 都不能 500，只返回 null（API 侧另有断言）。
    with pytest.raises(BackupError, match="not found"):
        verify_restore(
            job_id=str(uuid.uuid4()),
            control_url=control_url,
            evidence_dir=evidence_dir,
            mysql_command=MYSQL_SHIM,
        )


def test_expired_running_job_collapses_and_partial_target_is_not_reused(
    db_engine,
    unique_target,
    snapshot,
    evidence_dir,
    control_url,
    tmp_path,
):
    target_name, target_url = unique_target
    _create_partial_target(db_engine, target_name)
    started = restore_job.utcnow() - timedelta(hours=1)
    job_id = restore_job.create_running_job(
        control_url,
        target_name,
        started_at=started,
    )
    partial = restore_job.build_evidence(
        job_id=job_id,
        verdict=None,
        started_at=started,
        finished_at=None,
        source={"database": "source_test", "migration_revision": None},
        target={"database": target_name, "migration_revision": None},
        control_database=make_url(control_url).database,
        archive={"sha256": "a" * 64, "size_bytes": 16},
        database_dump={"sha256": "b" * 64, "size_bytes": 16},
        files={"count": 1, "manifest_sha256": "c" * 64},
        table_counts={},
        external_state_match=False,
        worker_stop={"confirmed": True, "confirmed_at": None},
        checks={name: False for name in restore_job.RESTORE_CHECKS},
        failure_point=None,
    )
    restore_job.write_evidence(evidence_dir, partial, overwrite=True)

    result = verify_restore(
        job_id=job_id,
        control_url=control_url,
        evidence_dir=evidence_dir,
        mysql_command=MYSQL_SHIM,
    )
    assert result["verified"] is False
    assert result.get("error_code") == "OPS_RESTORE_LEASE_EXPIRED"
    assert result.get("failure_point") == "lease_expired"

    job = _job_row(db_engine, job_id)
    assert job.status == "failed"
    assert job.error_code == "OPS_RESTORE_LEASE_EXPIRED"
    assert job.lease_until is None
    collapsed = restore_job.read_evidence(evidence_dir, job_id)
    assert collapsed is not None
    assert collapsed["verdict"] == "failed"
    assert collapsed["failure_point"] == "lease_expired"
    assert all(not item["ok"] for item in collapsed["checks"])
    assert not any(
        job_row.status == "succeeded"
        for job_row in _ops_restore_jobs(db_engine, target_name)
    )

    # 部分目标库只留给显式清理：再次恢复同目标必须拒绝且零导入。
    with pytest.raises(BackupError, match="already exists"):
        restore(
            encrypted=snapshot["encrypted"],
            target_url=target_url,
            private_dir=tmp_path / "restored-private",
            passphrase=snapshot["passphrase"],
            mysql_command=MYSQL_SHIM,
            workers_stopped=True,
            record_job=True,
            control_url=control_url,
            evidence_dir=evidence_dir,
        )
    assert _target_tables(db_engine, target_name) == ["marker"]
    refused = [
        row
        for row in _ops_restore_jobs(db_engine, target_name)
        if row.id != job_id
    ]
    assert len(refused) == 1
    assert refused[0].status == "failed"
    assert refused[0].error_code == "OPS_RESTORE_TARGET_EXISTS"
    refused_evidence = restore_job.read_evidence(evidence_dir, refused[0].id)
    assert refused_evidence["failure_point"] == "target_absent"
    assert refused_evidence["verdict"] == "failed"


def test_import_failure_drops_target_and_records_error_and_failure_point(
    db_engine,
    unique_target,
    evidence_dir,
    control_url,
    tmp_path,
):
    target_name, target_url = unique_target
    encrypted = _corrupt_archive(tmp_path)

    with pytest.raises(BackupError, match="database import failed"):
        restore(
            encrypted=encrypted,
            target_url=target_url,
            private_dir=tmp_path / "restored-private",
            passphrase=PASSPHRASE,
            mysql_command=MYSQL_SHIM,
            workers_stopped=True,
            record_job=True,
            control_url=control_url,
            evidence_dir=evidence_dir,
        )

    assert _database_exists(db_engine, target_name) is False
    jobs = _ops_restore_jobs(db_engine, target_name)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.status == "failed"
    assert job.error_code == "OPS_RESTORE_IMPORT_FAILED"
    assert job.lease_until is None
    assert job.processed == 11
    assert job.succeeded < job.processed
    assert job.failed == job.processed - job.succeeded
    evidence = restore_job.read_evidence(evidence_dir, job.id)
    assert evidence["verdict"] == "failed"
    assert evidence["failure_point"] == "import"
    checks = {item["name"]: item["ok"] for item in evidence["checks"]}
    assert checks["archive_hash"] is True
    assert checks["dump_hash"] is True
    assert checks["file_manifest"] is True
    assert checks["target_absent"] is True
    assert checks["table_counts"] is False
    assert checks["external_state"] is False
    assert checks["migration_revision"] is False

    # 失败后同一目标没有残留，可被下一次恢复使用（显式新调用，不自动重试）。
    assert _target_tables(db_engine, target_name) == []


def test_restore_requires_both_databases_to_be_test_schemas_with_zero_writes(
    db_engine,
    unique_target,
    snapshot,
    evidence_dir,
    tmp_path,
):
    source_name = make_url(os.environ["DATABASE_URL"]).database
    assert source_name and source_name.endswith("_test")
    production_control = str(
        make_url(os.environ["DATABASE_URL"]).set(database="f21_02j_control")
    )
    with pytest.raises(BackupError, match="control database"):
        restore(
            encrypted=snapshot["encrypted"],
            target_url=unique_target[1],
            private_dir=tmp_path / "restored-private",
            passphrase=snapshot["passphrase"],
            mysql_command=MYSQL_SHIM,
            workers_stopped=True,
            record_job=True,
            control_url=production_control,
            evidence_dir=evidence_dir,
        )
    assert _ops_restore_jobs(db_engine, unique_target[0]) == []
    assert _database_exists(db_engine, unique_target[0]) is False

    with pytest.raises(BackupError, match="restore database"):
        restore(
            encrypted=snapshot["encrypted"],
            target_url=str(
                make_url(os.environ["DATABASE_URL"]).set(database="f21_02j_target")
            ),
            private_dir=tmp_path / "restored-private2",
            passphrase=snapshot["passphrase"],
            mysql_command=MYSQL_SHIM,
            workers_stopped=True,
            record_job=True,
            control_url=os.environ["DATABASE_URL"],
            evidence_dir=evidence_dir,
        )


def test_cli_restore_records_ops_restore_job(
    db_engine,
    unique_target,
    snapshot,
    evidence_dir,
    control_url,
    tmp_path,
):
    target_name, target_url = unique_target
    restored_private = tmp_path / "cli-restored-private"
    completed = _run_cli(
        "restore",
        "--encrypted",
        str(snapshot["encrypted"]),
        "--target-url",
        target_url,
        "--control-url",
        control_url,
        "--private-dir",
        str(restored_private),
        "--mysql-command",
        MYSQL_SHIM_TEXT,
        "--workers-stopped",
        "--record-job",
        "--evidence-dir",
        str(evidence_dir),
        extra_env={"BACKUP_PASSPHRASE": snapshot["passphrase"]},
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["status"] == "ok"

    jobs = _ops_restore_jobs(db_engine, target_name)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.status == "succeeded"
    evidence = restore_job.read_evidence(evidence_dir, job.id)
    assert evidence["verdict"] == "succeeded"
    assert all(item["ok"] for item in evidence["checks"])
