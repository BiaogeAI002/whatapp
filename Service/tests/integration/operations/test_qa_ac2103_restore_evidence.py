"""AC21.03 独立验收（QA2）：F21.02-J ops_restore 证据链。

与作者用例相互独立：本文件不 import 作者的测试文件，也不使用其 pymysql CLI shim，
而是通过 `docker exec` 调用 MySQL 容器内**真实**的 `mysqldump` / `mysql` 二进制，
验证产品在真实 CLI 下的 dump/import、证据写入与 restore-verify 的独立复核能力。
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.modules.operations import restore_job
from app.modules.operations.backup import (
    BackupError,
    build_file_manifest,
    create_archive,
    decrypt_archive,
    encrypt_archive,
    load_manifest,
    restore,
    safe_extract_archive,
    sha256_file,
    verify_restore,
)
from app.modules.platform_jobs.models import PlatformJobRun

REPO_ROOT = Path(__file__).resolve().parents[4]
PASSPHRASE = "qa2-ac2103-passphrase"
MYSQL_CONTAINER = "infra-mysql-1"

# 真实 CLI 转发器：产品给出的 --host/--port/--user/--database/--execute 参数
# 原样翻译成容器内 mysqldump/mysql 调用，密码经 MYSQL_PWD 环境变量透传。
WRAPPER = """
import os
import subprocess
import sys


def parse(argv):
    opts = {
        "host": "127.0.0.1",
        "port": "3306",
        "user": "root",
        "database": None,
        "execute": None,
    }
    passthrough = []
    positional = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token.startswith("--"):
            key = token[2:]
            if key in opts and index + 1 < len(argv):
                opts[key] = argv[index + 1]
                index += 2
                continue
            passthrough.append(token)
            index += 1
            continue
        positional.append(token)
        index += 1
    if positional:
        opts["database"] = positional[-1]
    return opts, passthrough


def main():
    tool = sys.argv[1]
    opts, passthrough = parse(sys.argv[2:])
    inner = [
        "docker",
        "exec",
        "-i",
        "-e",
        f"MYSQL_PWD={os.environ.get('MYSQL_PWD', '')}",
        CONTAINER,
        tool,
        f"-h{opts['host']}",
        f"-P{opts['port']}",
        f"-u{opts['user']}",
        *passthrough,
    ]
    stdin = None
    if opts["execute"] is not None:
        inner += ["--execute", opts["execute"]]
        stdin = subprocess.DEVNULL
    if opts["database"]:
        inner.append(opts["database"])
    completed = subprocess.run(inner, stdin=stdin, check=False)
    return completed.returncode


CONTAINER = {container!r}
sys.exit(main())
""".replace("{container!r}", repr(MYSQL_CONTAINER))


def _require_test_url(url: str) -> str:
    assert (make_url(url).database or "").endswith("_test")
    return url


@pytest.fixture(scope="session")
def qa_control_url() -> str:
    url = os.environ.get("DATABASE_URL")
    assert url, "REQUIRE_MYSQL_TESTS=1 requires DATABASE_URL"
    return _require_test_url(url)


@pytest.fixture(scope="session")
def qa_cli(qa_control_url):
    """真实 mysqldump/mysql 命令；先自检容器内二进制可用。"""

    directory = Path("/var/tmp") / f"qa2-ac2103-cli-{uuid.uuid4().hex[:8]}"
    directory.mkdir(parents=True)
    wrapper = directory / "container_cli.py"
    wrapper.write_text(WRAPPER, encoding="utf-8")
    password = make_url(qa_control_url).password or ""
    probe = subprocess.run(
        [
            sys.executable,
            str(wrapper),
            "mysql",
            "--host",
            "127.0.0.1",
            "--port",
            "3306",
            "--user",
            "root",
            "--database",
            "mysql",
            "--batch",
            "--skip-column-names",
            "--execute",
            "SELECT 1",
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "MYSQL_PWD": password, "TMPDIR": "/var/tmp"},
        check=False,
    )
    assert probe.returncode == 0 and probe.stdout.strip() == "1", probe.stderr
    return {
        "mysql": [sys.executable, str(wrapper), "mysql"],
        "mysqldump": [sys.executable, str(wrapper), "mysqldump"],
    }


@pytest.fixture(scope="session")
def qa_mysql_text(qa_cli) -> str:
    return shlex.join(qa_cli["mysql"])


@pytest.fixture()
def qa_evidence_dir(tmp_path, monkeypatch) -> Path:
    directory = tmp_path / "ops-restore-evidence"
    monkeypatch.setenv("OPS_RESTORE_EVIDENCE_DIR", str(directory))
    return directory


@pytest.fixture()
def qa_target(qa_control_url, db_engine):
    name = f"wa_qa2_f2102g_{uuid.uuid4().hex[:10]}_test"
    target_url = (
        make_url(qa_control_url).set(database=name).render_as_string(hide_password=False)
    )
    yield name, target_url
    with db_engine.connect() as connection:
        connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{name}`")
        connection.commit()


@pytest.fixture()
def qa_snapshot(qa_control_url, qa_cli, tmp_path, make_tenant):
    from app.modules.operations.backup import backup

    tenant = make_tenant()
    private = tmp_path / "source-private"
    private.mkdir()
    (private / "attachment.txt").write_text("alpha", encoding="utf-8")
    output = tmp_path / "snapshot.waenc"
    manifest = backup(
        database_url=qa_control_url,
        private_dir=private,
        output=output,
        passphrase=PASSPHRASE,
        dump_command=qa_cli["mysqldump"],
        source_writes_stopped=True,
    )
    print(
        "PROBE snapshot real_cli=container-mysqldump "
        f"dump_bytes={manifest['database']['size']} "
        f"table_counts={manifest['table_counts']} files={len(manifest['files'])}"
    )
    return {
        "encrypted": output,
        "manifest": manifest,
        "tenant": tenant,
        "passphrase": PASSPHRASE,
    }


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT / "Service"),
        "TMPDIR": "/var/tmp",
        "BACKUP_PASSPHRASE": PASSPHRASE,
    }
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "Service/scripts/backup_restore.py"), *args],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )


def _restore_args(
    snapshot: dict,
    target_url: str,
    private: Path,
    control_url: str,
    evidence_dir: Path,
    mysql_text: str,
) -> list[str]:
    return [
        "restore",
        "--encrypted",
        str(snapshot["encrypted"]),
        "--target-url",
        target_url,
        "--private-dir",
        str(private),
        "--control-url",
        control_url,
        "--evidence-dir",
        str(evidence_dir),
        "--mysql-command",
        mysql_text,
        "--workers-stopped",
        "--record-job",
    ]


def _verify_args(
    job_id: str,
    control_url: str,
    evidence_dir: Path,
    mysql_text: str,
    *,
    private: Path | None,
) -> list[str]:
    args = [
        "restore-verify",
        "--job-id",
        job_id,
        "--control-url",
        control_url,
        "--evidence-dir",
        str(evidence_dir),
        "--mysql-command",
        mysql_text,
    ]
    if private is not None:
        args += ["--private-dir", str(private)]
    return args


def _latest_job(db_engine, target_name: str) -> PlatformJobRun:
    resource_id = restore_job.target_resource_id(target_name)
    with Session(db_engine) as session:
        rows = list(
            session.query(PlatformJobRun)
            .filter(
                PlatformJobRun.kind == restore_job.OPS_RESTORE_KIND,
                PlatformJobRun.resource_id == resource_id,
            )
            .order_by(PlatformJobRun.created_at)
            .all()
        )
    assert rows, "ops_restore job row missing"
    return rows[-1]


def _jobs_for(db_engine, target_name: str) -> list[PlatformJobRun]:
    resource_id = restore_job.target_resource_id(target_name)
    with Session(db_engine) as session:
        return list(
            session.query(PlatformJobRun)
            .filter(
                PlatformJobRun.kind == restore_job.OPS_RESTORE_KIND,
                PlatformJobRun.resource_id == resource_id,
            )
            .order_by(PlatformJobRun.created_at)
            .all()
        )


def _database_exists(db_engine, name: str) -> bool:
    with db_engine.connect() as connection:
        return bool(
            connection.exec_driver_sql(
                "SELECT COUNT(*) FROM information_schema.SCHEMATA "
                f"WHERE SCHEMA_NAME='{name}'"
            ).scalar_one()
        )


def _target_tables(db_engine, name: str) -> set[str]:
    with db_engine.connect() as connection:
        return set(
            connection.exec_driver_sql(
                "SELECT table_name FROM information_schema.tables "
                f"WHERE table_schema='{name}'"
            ).scalars()
        )


def _hash_consistent_broken_snapshot(source: Path, tmp_path: Path) -> Path:
    """结构合法、哈希自洽，但 dump 里引用不存在的表 → import 中途失败。"""

    plain = tmp_path / "tampered.tar.gz"
    decrypt_archive(source, plain, PASSPHRASE)
    root = tmp_path / "tampered"
    safe_extract_archive(plain, root)
    dump = root / "database.sql"
    dump.write_text(
        "CREATE TABLE partially_imported (id INT PRIMARY KEY);\n"
        "INSERT INTO partially_imported VALUES (1);\n"
        "INSERT INTO table_that_does_not_exist VALUES (1);\n",
        encoding="utf-8",
    )
    manifest = load_manifest(root)
    manifest["database"] = {
        "size": dump.stat().st_size,
        "sha256": sha256_file(dump),
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    broken_archive = tmp_path / "broken-snapshot.tar.gz"
    create_archive(root, broken_archive)
    broken = tmp_path / "broken.waenc"
    encrypt_archive(broken_archive, broken, PASSPHRASE)
    return broken


def test_success_evidence_and_tamper_is_independently_detected(
    qa_control_url,
    qa_cli,
    qa_mysql_text,
    qa_evidence_dir,
    qa_target,
    qa_snapshot,
    db_engine,
    tmp_path,
):
    target_name, target_url = qa_target
    private = tmp_path / "restore-private"

    restored = _run_cli(
        *_restore_args(
            qa_snapshot, target_url, private, qa_control_url, qa_evidence_dir, qa_mysql_text
        )
    )
    assert restored.returncode == 0, restored.stderr

    job = _latest_job(db_engine, target_name)
    assert job.status == "succeeded"
    assert job.error_code is None
    assert job.processed == len(restore_job.RESTORE_CHECKS) == 11
    assert job.succeeded == 11
    assert job.failed == 0
    assert job.lease_until is None

    evidence = restore_job.read_evidence(str(qa_evidence_dir), job.id)
    assert evidence is not None
    assert evidence["verdict"] == "succeeded"
    assert evidence["target"]["database"] == target_name
    assert evidence["control_database"] == make_url(qa_control_url).database
    assert evidence["archive"]["sha256"] == sha256_file(qa_snapshot["encrypted"])
    assert evidence["table_counts"] == qa_snapshot["manifest"]["table_counts"]
    assert evidence["files"]["count"] == 1
    assert evidence["external_state_match"] is True
    assert [item["name"] for item in evidence["checks"]] == list(
        restore_job.RESTORE_CHECKS
    )
    assert all(item["ok"] for item in evidence["checks"])

    green = _run_cli(
        *_verify_args(
            job.id, qa_control_url, qa_evidence_dir, qa_mysql_text, private=private
        )
    )
    assert green.returncode == 0, green.stdout + green.stderr
    green_payload = json.loads(green.stdout)
    assert green_payload["verified"] is True, green_payload
    assert "recomputed" in green_payload

    # 证据里 files.count=1：不给私有目录就无法独立复核文件，必须红而不是“信证据”。
    blind = _run_cli(
        *_verify_args(
            job.id, qa_control_url, qa_evidence_dir, qa_mysql_text, private=None
        )
    )
    assert blind.returncode == 1
    blind_payload = json.loads(blind.stdout)
    assert blind_payload["verified"] is False
    assert any("private dir" in reason for reason in blind_payload["reasons"])

    # 篡改目标库：删掉一行（tenants 的那一行）→ 必须红。
    tenant_id = qa_snapshot["tenant"]["id"]
    engine = create_engine(target_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM tenants "
                    "WHERE id = UNHEX(REPLACE(:id, '-', ''))"
                ),
                {"id": tenant_id},
            )
        tampered = _run_cli(
            *_verify_args(
                job.id, qa_control_url, qa_evidence_dir, qa_mysql_text, private=private
            )
        )
        assert tampered.returncode == 1, tampered.stdout
        payload = json.loads(tampered.stdout)
        assert payload["verified"] is False
        assert any(
            "recomputed table counts differ" in reason for reason in payload["reasons"]
        ), payload["reasons"]
        # 证据文件本身仍是 succeeded：红只能来自对目标库的重新计算。
        still = restore_job.read_evidence(str(qa_evidence_dir), job.id)
        assert still is not None and still["verdict"] == "succeeded"

        # 还原那行 → 再次绿，证明确实是按真实数据复核。
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO tenants (id, created_at, updated_at, version, code,"
                    " name, description, status, timezone, expires_at)"
                    " VALUES (UNHEX(REPLACE(:id, '-', '')), :created_at,"
                    " :updated_at, 1, :code, :name, NULL, 'active',"
                    " 'Asia/Shanghai', NULL)"
                ),
                {
                    "id": tenant_id,
                    "created_at": qa_snapshot["tenant"]["created_at"],
                    "updated_at": qa_snapshot["tenant"]["updated_at"],
                    "code": qa_snapshot["tenant"]["code"],
                    "name": qa_snapshot["tenant"]["name"],
                },
            )
        healed = _run_cli(
            *_verify_args(
                job.id, qa_control_url, qa_evidence_dir, qa_mysql_text, private=private
            )
        )
        assert healed.returncode == 0, healed.stdout
        assert json.loads(healed.stdout)["verified"] is True

        # 删一张表（audit_logs）→ 计数集合缺键 → 同样必须红。
        with engine.begin() as connection:
            connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            connection.execute(text("DROP TABLE audit_logs"))
            connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        dropped = _run_cli(
            *_verify_args(
                job.id, qa_control_url, qa_evidence_dir, qa_mysql_text, private=private
            )
        )
        assert dropped.returncode == 1, dropped.stdout
        dropped_payload = json.loads(dropped.stdout)
        assert dropped_payload["verified"] is False
        assert any(
            "recomputed table counts differ" in reason
            for reason in dropped_payload["reasons"]
        ), dropped_payload["reasons"]
    finally:
        engine.dispose()

    # 已成功恢复的目标库再恢复一次：TARGET_EXISTS，且零导入（目标表集合不变）。
    tables_before = _target_tables(db_engine, target_name)
    with pytest.raises(BackupError) as caught:
        restore(
            encrypted=qa_snapshot["encrypted"],
            target_url=target_url,
            private_dir=tmp_path / "second-private",
            passphrase=PASSPHRASE,
            mysql_command=qa_cli["mysql"],
            workers_stopped=True,
            record_job=True,
            control_url=qa_control_url,
            evidence_dir=qa_evidence_dir,
        )
    assert "already exists" in str(caught.value)
    jobs = _jobs_for(db_engine, target_name)
    assert jobs[-1].status == "failed"
    assert jobs[-1].error_code == "OPS_RESTORE_TARGET_EXISTS"
    assert jobs[-1].error_code in restore_job.RESTORE_ERROR_CODES
    assert _target_tables(db_engine, target_name) == tables_before
    print(
        "PROBE success "
        f"job_status={job.status} checks={job.succeeded}/{job.processed} "
        f"evidence_verdict={evidence['verdict']} "
        f"counts_match={evidence['table_counts'] == qa_snapshot['manifest']['table_counts']} "
        f"verify_green={green_payload['verified']} "
        "blind_reason=private_dir_missing "
        f"tamper_reason={payload['reasons']} "
        f"healed_green={json.loads(healed.stdout)['verified']} "
        f"drop_reason={dropped_payload['reasons']} "
        "second_restore=OPS_RESTORE_TARGET_EXISTS zero_import=True"
    )


def test_lease_expired_collapses_and_partial_target_not_reused(
    qa_control_url,
    qa_mysql_text,
    qa_evidence_dir,
    qa_snapshot,
    qa_target,
    qa_cli,
    db_engine,
    tmp_path,
):
    target_name, target_url = qa_target
    started = restore_job.utcnow() - timedelta(hours=2)
    job_id = restore_job.create_running_job(
        qa_control_url,
        target_name,
        started_at=started,
    )
    checks = {name: False for name in restore_job.RESTORE_CHECKS}
    partial = restore_job.build_evidence(
        job_id=job_id,
        verdict=None,
        started_at=started,
        finished_at=None,
        source={},
        target={"database": target_name},
        control_database=make_url(qa_control_url).database or "",
        archive={},
        database_dump={},
        files={},
        table_counts={},
        external_state_match=False,
        worker_stop={"confirmed": False},
        checks=checks,
        failure_point=None,
    )
    restore_job.write_evidence(str(qa_evidence_dir), partial, overwrite=True)

    # 模拟进程被杀：目标库已建、导入只做了一半。
    with db_engine.connect() as connection:
        connection.exec_driver_sql(f"CREATE DATABASE `{target_name}`")
        connection.commit()
    with create_engine(target_url).begin() as connection:
        connection.execute(text("CREATE TABLE marker (id INT PRIMARY KEY)"))
        connection.execute(text("INSERT INTO marker VALUES (1)"))

    result = _run_cli(
        *_verify_args(
            job_id, qa_control_url, qa_evidence_dir, qa_mysql_text, private=None
        )
    )
    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["verified"] is False
    assert payload["status"] == "failed"
    assert payload["error_code"] == "OPS_RESTORE_LEASE_EXPIRED"
    assert payload["failure_point"] == "lease_expired"
    assert payload["verdict"] != "succeeded"

    job = restore_job.get_job(qa_control_url, job_id)
    assert job is not None
    assert job.status == "failed"
    assert job.error_code == "OPS_RESTORE_LEASE_EXPIRED"
    assert job.error_code in restore_job.RESTORE_ERROR_CODES
    assert job.lease_until is None
    collapsed = restore_job.read_evidence(str(qa_evidence_dir), job_id)
    assert collapsed is not None
    assert collapsed["verdict"] == "failed"
    assert collapsed["failure_point"] == "lease_expired"
    assert collapsed["target"]["database"] == target_name

    # 同一目标库再恢复：部分目标不复用 → TARGET_EXISTS，且零导入。
    with pytest.raises(BackupError) as caught:
        restore(
            encrypted=qa_snapshot["encrypted"],
            target_url=target_url,
            private_dir=tmp_path / "second-private",
            passphrase=PASSPHRASE,
            mysql_command=qa_cli["mysql"],
            workers_stopped=True,
            record_job=True,
            control_url=qa_control_url,
            evidence_dir=qa_evidence_dir,
        )
    assert "already exists" in str(caught.value)
    assert _target_tables(db_engine, target_name) == {"marker"}
    with create_engine(target_url).connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM marker")).scalar_one() == 1
    jobs = _jobs_for(db_engine, target_name)
    assert [row.status for row in jobs] == ["failed", "failed"]
    assert jobs[-1].error_code == "OPS_RESTORE_TARGET_EXISTS"
    print(
        "PROBE lease_expired "
        f"verify_error={payload['error_code']} failure_point={payload['failure_point']} "
        f"verdict={collapsed['verdict']} job_status={job.status} "
        "partial_target_tables={{'marker'}} "
        f"second_restore={jobs[-1].error_code} zero_import=True"
    )


def test_import_failure_drops_target_with_zero_committed_data(
    qa_control_url,
    qa_mysql_text,
    qa_evidence_dir,
    qa_snapshot,
    qa_target,
    qa_cli,
    db_engine,
    tmp_path,
):
    target_name, target_url = qa_target
    broken = _hash_consistent_broken_snapshot(qa_snapshot["encrypted"], tmp_path)
    private = tmp_path / "restore-private"

    result = _run_cli(
        *_restore_args(
            {
                "encrypted": broken,
                "manifest": qa_snapshot["manifest"],
                "passphrase": PASSPHRASE,
            },
            target_url,
            private,
            qa_control_url,
            qa_evidence_dir,
            qa_mysql_text,
        )
    )
    assert result.returncode == 2, result.stdout + result.stderr

    job = _latest_job(db_engine, target_name)
    assert job.status == "failed"
    assert job.error_code == "OPS_RESTORE_IMPORT_FAILED"
    assert job.error_code in restore_job.RESTORE_ERROR_CODES
    assert job.lease_until is None
    evidence = restore_job.read_evidence(str(qa_evidence_dir), job.id)
    assert evidence is not None
    assert evidence["verdict"] == "failed"
    assert evidence["failure_point"] == "import"
    assert not _database_exists(db_engine, target_name)

    # 目标已判死删除；再次恢复会重新尝试并再次失败（不会留下半成品库）。
    with pytest.raises(BackupError) as caught:
        restore(
            encrypted=broken,
            target_url=target_url,
            private_dir=tmp_path / "second-private",
            passphrase=PASSPHRASE,
            mysql_command=qa_cli["mysql"],
            workers_stopped=True,
            record_job=True,
            control_url=qa_control_url,
            evidence_dir=qa_evidence_dir,
        )
    assert "database dump" in str(caught.value) or "import" in str(caught.value).lower()
    assert not _database_exists(db_engine, target_name)
    jobs = _jobs_for(db_engine, target_name)
    assert [row.status for row in jobs] == ["failed", "failed"]
    assert all(
        row.error_code in restore_job.RESTORE_ERROR_CODES for row in jobs
    )
    assert _target_tables(db_engine, target_name) == set()
    print(
        "PROBE import_failure "
        f"error_code={job.error_code} failure_point={evidence['failure_point']} "
        "db_dropped=True "
        f"second_attempt_error={jobs[-1].error_code} zero_committed_data=True"
    )


def test_boundary_rejects_non_test_databases_with_zero_writes(
    qa_control_url,
    qa_mysql_text,
    qa_evidence_dir,
    qa_snapshot,
    qa_target,
    qa_cli,
    db_engine,
    tmp_path,
):
    target_name, target_url = qa_target
    bad_target = (
        make_url(qa_control_url)
        .set(database="wa_qa2_f2102g_prod")
        .render_as_string(hide_password=False)
    )
    with pytest.raises(BackupError) as caught:
        restore(
            encrypted=qa_snapshot["encrypted"],
            target_url=bad_target,
            private_dir=tmp_path / "target-private",
            passphrase=PASSPHRASE,
            mysql_command=qa_cli["mysql"],
            workers_stopped=True,
            record_job=True,
            control_url=qa_control_url,
            evidence_dir=qa_evidence_dir,
        )
    assert "restore database test schema identifier is invalid" in str(caught.value)
    assert not _database_exists(db_engine, "wa_qa2_f2102g_prod")
    assert _jobs_for(db_engine, "wa_qa2_f2102g_prod") == []
    assert not list(Path(qa_evidence_dir).glob("*.json"))
    assert not _database_exists(db_engine, target_name)

    bad_control = (
        make_url(qa_control_url)
        .set(database="wa_qa2_f2102g_control_prod")
        .render_as_string(hide_password=False)
    )
    with pytest.raises(BackupError) as caught:
        restore(
            encrypted=qa_snapshot["encrypted"],
            target_url=target_url,
            private_dir=tmp_path / "control-private",
            passphrase=PASSPHRASE,
            mysql_command=qa_cli["mysql"],
            workers_stopped=True,
            record_job=True,
            control_url=bad_control,
            evidence_dir=qa_evidence_dir,
        )
    assert "control database test schema identifier is invalid" in str(caught.value)
    assert not _database_exists(db_engine, target_name)
    assert _jobs_for(db_engine, target_name) == []
    assert not list(Path(qa_evidence_dir).glob("*.json"))
    print(
        "PROBE boundary target_rejected=restore_database_test_schema_invalid "
        "control_rejected=control_database_test_schema_invalid "
        "target_created=False job_rows=0 evidence_files=0"
    )


def test_verify_recomputes_files_and_counts_not_just_evidence(
    qa_control_url,
    qa_mysql_text,
    qa_evidence_dir,
    qa_snapshot,
    qa_target,
    qa_cli,
    db_engine,
    tmp_path,
):
    target_name, target_url = qa_target
    private = tmp_path / "restore-private"
    restored = _run_cli(
        *_restore_args(
            qa_snapshot, target_url, private, qa_control_url, qa_evidence_dir, qa_mysql_text
        )
    )
    assert restored.returncode == 0, restored.stderr
    job = _latest_job(db_engine, target_name)

    # 篡改恢复出的私有文件 → verify 必须重新算哈希并红。
    victim = private / "attachment.txt"
    victim.write_text("tampered", encoding="utf-8")
    tampered = verify_restore(
        job_id=job.id,
        control_url=qa_control_url,
        evidence_dir=qa_evidence_dir,
        mysql_command=qa_cli["mysql"],
        private_dir=private,
    )
    assert tampered["verified"] is False
    assert any(
        "recomputed private file manifest differs" in reason
        for reason in tampered["reasons"]
    ), tampered["reasons"]
    assert build_file_manifest(private)[0].sha256 == sha256_file(victim)
    print(
        "PROBE file_tamper "
        f"verify_verified={tampered['verified']} reasons={tampered['reasons']}"
    )
