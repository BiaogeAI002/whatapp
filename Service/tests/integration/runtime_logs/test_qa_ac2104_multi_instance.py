"""AC21.04 独立验收（QA2）：F21.01-H 多实例运行日志。

独立于作者用例：真子进程 bootstrap 写日志、逐文件/逐行来源绑定、容量上界、
DTO 白名单、旧布局只经 CLI 显式开关读取。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identity"))
from support_fixtures import p_login as _p_login

from app.modules.runtime_logs.service import read_runtime_logs

REPO_ROOT = Path(__file__).resolve().parents[4]
LOG_QUERY = REPO_ROOT / "scripts" / "log_query.py"
URL = "/api/v1/platform-runtime-logs"
ORIGIN = {"Origin": "http://testserver"}

_CHILD = """
import logging
import sys

from app.core.config import Settings
from app.core.logging import configure_logging, instance_id

log_dir, count, prefix, level = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
configure_logging(
    Settings(app_env="test", log_output="file", log_dir=log_dir, log_level="INFO")
)
logger = logging.getLogger("app.core.request_logging")
for index in range(count):
    if level == "warning":
        logger.warning(
            "HTTP request rejected",
            extra={
                "event": "http_error",
                "request_id": f"{prefix}-{index}",
                "status": 500,
                "code": "INTERNAL",
            },
        )
    else:
        logger.info(
            "HTTP request finished",
            extra={
                "event": "http_access",
                "request_id": f"{prefix}-{index}",
                "status": 200,
                "duration_ms": index,
                "completed": True,
            },
        )
logging.shutdown()
print(instance_id(), flush=True)
"""


def _run_writer(log_dir: Path, lines: int, prefix: str, level: str = "info") -> str:
    script = log_dir.parent / f"qa-writer-{prefix}.py"
    script.write_text(_CHILD, encoding="utf-8")
    environment = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT / "Service"),
        "TMPDIR": "/var/tmp",
    }
    completed = subprocess.run(
        [sys.executable, str(script), str(log_dir), str(lines), prefix, level],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    instance = completed.stdout.strip().splitlines()[-1]
    assert uuid.UUID(instance).version == 4
    return instance


def _record(
    instance: str,
    request_id: str,
    *,
    ts: str = "2026-12-01T05:00:00+0000",
    level: str = "INFO",
    logger: str = "app.core.request_logging",
    event: str = "http_access",
    **extra: object,
) -> dict:
    return {
        "ts": ts,
        "instance_id": instance,
        "level": level,
        "logger": logger,
        "event": event,
        "request_id": request_id,
        **extra,
    }


def _write_lines(path: Path, records: list[dict | str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        record if isinstance(record, str) else json.dumps(record, ensure_ascii=False)
        for record in records
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _set_mtime(path: Path, value: int) -> None:
    os.utime(path, (value, value))


def _login(client, db_engine, make_user, make_platform_membership, mfa_keyring):
    _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.runtime_logs.read",),
    )


def _api(client, tmp_path: Path, query: str = ""):
    client.app.state.settings.log_dir = str(tmp_path)
    client.app.state.settings.log_output = "stdout,file"
    return client.get(URL + query)


def test_two_real_processes_and_restart_bind_records_to_instance(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    first = _run_writer(log_dir, 2, "first")
    second = _run_writer(log_dir, 2, "second")
    assert first != second
    for instance in (first, second):
        assert (log_dir / f"app-{instance}.jsonl").is_file()

    _login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = _api(client, log_dir, "?limit=200")
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    assert len(rows) == 4
    assert {row["instance_id"] for row in rows} == {first, second}
    assert {row["stream"] for row in rows} == {"app"}
    for row in rows:
        prefix = "first" if row["instance_id"] == first else "second"
        assert row["request_id"].startswith(prefix + "-")

    restarted = _run_writer(log_dir, 1, "restart")
    assert restarted not in {first, second}
    again = _api(client, log_dir, "?limit=200")
    assert again.status_code == 200
    rows = again.json()["data"]
    assert len(rows) == 5
    assert {row["instance_id"] for row in rows} == {first, second, restarted}
    print(
        "PROBE multi_instance "
        f"instances={[first, second, restarted]} rows={len(rows)} "
        "per_process_stable=True restart_new_id=True"
    )


def test_dirty_records_and_legacy_file_are_invisible_without_500(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    owner = str(uuid.uuid4())
    other = str(uuid.uuid4())
    _write_lines(
        log_dir / f"app-{owner}.jsonl",
        [
            _record(owner, "good-1"),
            _record(other, "mismatch-1"),
            {k: v for k, v in _record(owner, "missing-1").items() if k != "instance_id"},
            "not-json-at-all",
        ],
    )
    _write_lines(
        log_dir / f"error-{owner}.jsonl",
        [
            _record(
                owner,
                "error-1",
                level="WARNING",
                event="http_error",
                status=500,
                code="INTERNAL",
            )
        ],
    )
    legacy = log_dir / "app.jsonl"
    _write_lines(legacy, [_record(owner, "legacy-1")])
    legacy_before = legacy.read_bytes()

    _login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = _api(client, log_dir, "?limit=200")
    assert response.status_code == 200, response.text
    request_ids = {row["request_id"] for row in response.json()["data"]}
    assert request_ids == {"good-1", "error-1"}
    assert legacy.read_bytes() == legacy_before
    assert legacy.is_file()
    print(
        "PROBE dirty_data "
        "foreign_instance=absent missing_instance=absent legacy_file=absent "
        "valid_rows=2 http=200 legacy_file_kept=True"
    )


def test_capacity_bounds_keep_newest_and_drop_oldest(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    newest, middle, oldest = (str(uuid.uuid4()) for _ in range(3))
    _write_lines(
        log_dir / f"app-{newest}.jsonl",
        [
            _record(
                newest,
                f"new-{index}",
                ts=f"2026-12-01T09:{index // 60:02d}:{index % 60:02d}+0000",
            )
            for index in range(300)
        ],
    )
    _write_lines(
        log_dir / f"app-{middle}.jsonl",
        [
            _record(
                middle,
                f"mid-{index}",
                ts=f"2026-12-01T08:{index // 60:02d}:{index % 60:02d}+0000",
            )
            for index in range(300)
        ],
    )
    _write_lines(
        log_dir / f"app-{oldest}.jsonl",
        [
            _record(
                oldest,
                f"old-{index}",
                ts=f"2026-12-01T07:{index // 60 % 60:02d}:00+0000",
            )
            for index in range(21_000)
        ],
    )
    _set_mtime(log_dir / f"app-{newest}.jsonl", 1_700_000_300)
    _set_mtime(log_dir / f"app-{middle}.jsonl", 1_700_000_200)
    _set_mtime(log_dir / f"app-{oldest}.jsonl", 1_700_000_100)

    rows = read_runtime_logs(log_dir, limit=25_000)
    ids = {row["request_id"] for row in rows}
    assert len(rows) <= 20_000
    assert len(rows) < 21_600
    assert {f"new-{index}" for index in range(300)} <= ids
    assert {f"mid-{index}" for index in range(300)} <= ids
    assert "old-0" not in ids
    assert f"old-{20_999}" in ids

    _login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = _api(client, log_dir, "?limit=200")
    assert response.status_code == 200, response.text
    api_rows = response.json()["data"]
    assert len(api_rows) == 200
    assert all(row["instance_id"] != oldest for row in api_rows)

    # 33 个实例：mtime 最旧的那一个不出现，其余 32 个各有一条。
    many = tmp_path / "many"
    many.mkdir()
    instances = []
    for index in range(33):
        instance = str(uuid.uuid4())
        instances.append(instance)
        path = many / f"app-{instance}.jsonl"
        _write_lines(path, [_record(instance, f"many-{index}")])
        _set_mtime(path, 1_700_100_000 + index)
    many_rows = read_runtime_logs(many, limit=100)
    seen = {row["request_id"] for row in many_rows}
    assert seen == {f"many-{index}" for index in range(1, 33)}
    assert "many-0" not in seen
    assert len(many_rows) == 32
    many_api = _api(client, many, "?limit=200")
    assert many_api.status_code == 200, many_api.text

    # 单行 > 4096 B 被跳过；单文件 > 20 MiB 被整体跳过。
    bigline_dir = tmp_path / "bigline"
    bigline_dir.mkdir()
    short_id = str(uuid.uuid4())
    oversized = _record(short_id, "long-1", pad="x" * 5000)
    _write_lines(bigline_dir / f"app-{short_id}.jsonl", [_record(short_id, "short-1"), oversized])
    bigline_rows = read_runtime_logs(bigline_dir, limit=100)
    assert {row["request_id"] for row in bigline_rows} == {"short-1"}

    huge_dir = tmp_path / "huge"
    huge_dir.mkdir()
    huge_instance = str(uuid.uuid4())
    filler = "y" * 900
    huge_path = huge_dir / f"app-{huge_instance}.jsonl"
    with huge_path.open("w", encoding="utf-8") as stream:
        for index in range(24_000):
            stream.write(
                json.dumps(_record(huge_instance, f"huge-{index}", pad=filler)) + "\n"
            )
    assert huge_path.stat().st_size > 20 * 1024 * 1024
    survivor = str(uuid.uuid4())
    _write_lines(huge_dir / f"app-{survivor}.jsonl", [_record(survivor, "survivor-1")])
    huge_rows = read_runtime_logs(huge_dir, limit=100)
    assert {row["request_id"] for row in huge_rows} == {"survivor-1"}
    huge_api = _api(client, huge_dir, "?limit=200")
    assert huge_api.status_code == 200, huge_api.text
    print(
        "PROBE capacity "
        f"total_rows={len(rows)} cap_lines=20000 oldest_tail_dropped=True "
        f"instances_33_seen={len(many_rows)} oldest_instance_absent=True "
        "long_line_skipped=True huge_file_skipped=True http=200"
    )


def test_dto_whitelist_and_no_instance_filter(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    instance = str(uuid.uuid4())
    _write_lines(
        log_dir / f"app-{instance}.jsonl",
        [
            _record(instance, "safe-1", method="GET", path="/api/v1/secret"),
            _record(
                instance,
                "noisy-1",
                ts="2026-12-01T05:00:01+0000",
                method="POST",
                path="/api/v1/secret",
                query="token=tok-SECRET",
                tenant_id="tenant-SECRET",
                message_id="message-SECRET",
                phone="+8613800000000",
                token="tok-SECRET",
                pid=4242,
                hostname="host-SECRET",
                container="container-SECRET",
                filename="/var/tmp/logs/app.jsonl",
                stack="Traceback (most recent call last)",
            ),
        ],
    )
    _login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = _api(client, log_dir, "?limit=200")
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    assert len(rows) == 2
    allowed = {
        "occurred_at",
        "level",
        "event",
        "component",
        "request_id",
        "summary",
        "metadata",
        "instance_id",
        "stream",
    }
    serialized = json.dumps(rows, ensure_ascii=False)
    for row in rows:
        assert set(row) == allowed
        assert set(row["metadata"]) <= {"status", "duration_ms", "code", "completed"}
    for forbidden in (
        "GET",
        "POST",
        "tok-SECRET",
        "tenant-SECRET",
        "message-SECRET",
        "+8613800000000",
        "host-SECRET",
        "container-SECRET",
        "/var/tmp",
        "Traceback",
        "4242",
    ):
        assert forbidden not in serialized, forbidden

    filtered = _api(client, log_dir, f"?limit=200&instance={instance}")
    assert filtered.status_code == 200
    assert [row["request_id"] for row in filtered.json()["data"]] == [
        row["request_id"] for row in rows
    ]
    other = _api(client, log_dir, f"?limit=200&instance_id={uuid.uuid4()}")
    assert other.status_code == 200
    assert [row["request_id"] for row in other.json()["data"]] == [
        row["request_id"] for row in rows
    ]
    assert _api(client, log_dir, "?limit=201").status_code == 422
    print(
        "PROBE dto "
        f"keys={sorted(allowed)} forbidden_absent=True "
        "instance_filter_accepted=false bad_limit=422"
    )


def test_cli_defaults_to_instance_layout_and_legacy_is_explicit(
    tmp_path,
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    instance = str(uuid.uuid4())
    _write_lines(log_dir / f"app-{instance}.jsonl", [_record(instance, "cli-1")])
    _write_lines(
        log_dir / f"error-{instance}.jsonl",
        [_record(instance, "cli-err-1", level="WARNING", event="http_error", status=500)],
    )
    legacy = log_dir / "app.jsonl"
    _write_lines(legacy, [_record(instance, "legacy-fresh", ts="2026-12-01T09:59:59+0000")])

    environment = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT / "Service"),
        "TMPDIR": "/var/tmp",
    }
    default = subprocess.run(
        [sys.executable, str(LOG_QUERY), "tail", "--lines", "10", "--log-dir", str(log_dir)],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert default.returncode == 0, default.stderr
    emitted = [json.loads(line) for line in default.stdout.splitlines() if line.strip()]
    assert [item["request_id"] for item in emitted] == ["cli-1"]
    assert emitted[0]["instance_id"] == instance
    assert emitted[0]["stream"] == "app"
    assert "legacy" not in default.stderr.lower()

    legacy_mode = subprocess.run(
        [
            sys.executable,
            str(LOG_QUERY),
            "tail",
            "--lines",
            "10",
            "--legacy-layout",
            "--log-dir",
            str(log_dir),
        ],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert legacy_mode.returncode == 0, legacy_mode.stderr
    assert "legacy-layout" in legacy_mode.stderr
    assert "may predate the current process start" in legacy_mode.stderr
    legacy_rows = [json.loads(line) for line in legacy_mode.stdout.splitlines() if line.strip()]
    assert [item["request_id"] for item in legacy_rows] == ["legacy-fresh"]
    assert legacy_rows[0]["legacy_layout"] is True

    errors = subprocess.run(
        [sys.executable, str(LOG_QUERY), "errors", "--lines", "10", "--log-dir", str(log_dir)],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert errors.returncode == 0, errors.stderr
    error_rows = [json.loads(line) for line in errors.stdout.splitlines() if line.strip()]
    assert [item["request_id"] for item in error_rows] == ["cli-err-1"]
    assert error_rows[0]["stream"] == "error"
    print(
        "PROBE cli "
        "default_instance_only=True instance_id_present=True stream_present=True "
        "legacy_explicit=True legacy_note=True fresh_legacy_hidden_by_default=True"
    )


def test_invalid_instance_file_names_are_ignored(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    valid = str(uuid.uuid4())
    version1 = "11111111-1111-1111-8111-111111111111"
    not_uuid = "00000000-0000-0000-0000-000000000000"
    _write_lines(log_dir / f"app-{valid}.jsonl", [_record(valid, "valid-1")])
    _write_lines(log_dir / f"app-{version1}.jsonl", [_record(version1, "version1-1")])
    _write_lines(log_dir / f"app-{not_uuid}.jsonl", [_record(not_uuid, "nil-1")])
    _write_lines(log_dir / "app.jsonl", [_record(valid, "pre-f21-1")])
    _write_lines(log_dir / "app-extra.jsonl", [_record(valid, "extra-1")])
    (log_dir / f"app-{uuid.uuid4()}.jsonl").symlink_to(log_dir / f"app-{valid}.jsonl")
    rows = read_runtime_logs(log_dir, limit=100)
    assert {row["request_id"] for row in rows} == {"valid-1"}
    print(
        "PROBE filename_validation "
        "valid_v4=read invalid_version=ignored nil_uuid=ignored "
        "legacy_name=ignored extra_name=ignored symlink=ignored"
    )
