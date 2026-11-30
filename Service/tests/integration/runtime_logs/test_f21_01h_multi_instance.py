"""AC21.04: multi-instance runtime logs, dirty data and bounded capacity."""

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
_URL = "/api/v1/platform-runtime-logs"

_CHILD_SOURCE = '''
import logging
import sys

from app.core.config import Settings
from app.core.logging import configure_logging, instance_id

log_dir, count, prefix = sys.argv[1], int(sys.argv[2]), sys.argv[3]
configure_logging(
    Settings(app_env="test", log_output="file", log_dir=log_dir, log_level="INFO")
)
logger = logging.getLogger("app.core.request_logging")
for index in range(count):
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
print(instance_id())
'''


def _run_writer(log_dir: Path, lines: int, prefix: str) -> subprocess.CompletedProcess[str]:
    script = log_dir.parent / f"writer-{prefix}.py"
    script.write_text(_CHILD_SOURCE, encoding="utf-8")
    environment = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT / "Service"),
        "TMPDIR": "/var/tmp",
    }
    return subprocess.run(
        [sys.executable, str(script), str(log_dir), str(lines), prefix],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(REPO_ROOT),
        check=False,
    )


def _payload(instance: str, *, ts: str, request_id: str, **extra: object) -> dict:
    return {
        "ts": ts,
        "instance_id": instance,
        "level": "INFO",
        "logger": "app.core.request_logging",
        "event": "http_access",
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


def _set_mtimes(directory: Path, order: list[str]) -> None:
    base = 1_700_000_000
    for offset, name in enumerate(order):
        path = directory / name
        os.utime(path, (base + offset, base + offset))


def _login_reader(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
) -> None:
    _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.runtime_logs.read",),
    )


def test_two_real_processes_produce_distinct_instances_and_api_lists_them(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    first = _run_writer(log_dir, 3, "first")
    second = _run_writer(log_dir, 2, "second")
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr

    files = sorted(path.name for path in log_dir.glob("app-*.jsonl"))
    assert len(files) == 2
    instances = {
        name[len("app-") : -len(".jsonl")] for name in files
    }
    assert len(instances) == 2
    for instance in instances:
        records = [
            json.loads(line)
            for line in (log_dir / f"app-{instance}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        assert len(records) >= 1
        assert {str(record["instance_id"]) for record in records} == {instance}
        assert uuid.UUID(instance).version == 4
        assert str(uuid.UUID(instance)) == instance
        # 不是 hostname、pid 或它们的拼接
        assert instance != str(os.getpid())

    restarted_process = _run_writer(log_dir, 1, "restart")
    assert restarted_process.returncode == 0, restarted_process.stderr
    restarted = restarted_process.stdout.strip()
    assert restarted not in instances
    files_after = sorted(path.name for path in log_dir.glob("app-*.jsonl"))
    assert len(files_after) == 3
    assert restarted in {name[len("app-") : -len(".jsonl")] for name in files_after}

    client.app.state.settings.log_dir = str(log_dir)
    client.app.state.settings.log_output = "file"
    _login_reader(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = client.get(_URL, params={"limit": 200})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert {row["instance_id"] for row in data} == instances | {restarted}
    assert {row["stream"] for row in data} == {"app"}
    for row in data:
        assert uuid.UUID(row["instance_id"]).version == 4
        assert "path" not in row and "method" not in row


def test_dirty_records_and_legacy_files_are_invisible_and_left_on_disk(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    good = "33333333-3333-4333-8333-333333333333"
    other = "44444444-4444-4444-8444-444444444444"
    missing = _payload(good, ts="2026-11-03T05:00:03+0000", request_id="missing")
    del missing["instance_id"]
    _write_lines(
        log_dir / f"app-{good}.jsonl",
        [
            _payload(good, ts="2026-11-03T05:00:01+0000", request_id="good"),
            _payload(other, ts="2026-11-03T05:00:02+0000", request_id="mismatch"),
            missing,
        ],
    )
    legacy = log_dir / "app.jsonl"
    legacy.write_text(
        json.dumps(
            {
                "ts": "2026-11-03T05:00:04+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "legacy",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    legacy_before = legacy.read_text(encoding="utf-8")

    not_v4 = "55555555-5555-5555-8555-555555555555"
    _write_lines(
        log_dir / f"app-{not_v4}.jsonl",
        [_payload(not_v4, ts="2026-11-03T05:00:05+0000", request_id="illegal-uuid")],
    )

    rows = read_runtime_logs(log_dir)
    assert [row["request_id"] for row in rows] == ["good"]

    client.app.state.settings.log_dir = str(log_dir)
    client.app.state.settings.log_output = "file"
    _login_reader(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = client.get(_URL)
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert [row["request_id"] for row in body] == ["good"]
    assert legacy.exists()
    assert legacy.read_text(encoding="utf-8") == legacy_before
    assert not any(row["request_id"] == "legacy" for row in body)


def test_global_line_budget_truncates_instead_of_erroring(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    newest = "66666666-6666-4666-8666-666666666666"
    middle = "77777777-7777-4777-8777-777777777777"
    oldest = "88888888-8888-4888-8888-888888888888"
    _write_lines(
        log_dir / f"app-{newest}.jsonl",
        [
            _payload(newest, ts="2026-11-03T10:00:00+0000", request_id=f"a-{index}")
            for index in range(15_000)
        ],
    )
    _write_lines(
        log_dir / f"app-{middle}.jsonl",
        [
            _payload(middle, ts="2026-11-03T09:00:00+0000", request_id=f"b-{index}")
            for index in range(10_000)
        ],
    )
    _write_lines(
        log_dir / f"app-{oldest}.jsonl",
        # 最旧实例给一个最新的 occurred_at：一旦被扫描就会排到最前，探针可观测。
        [_payload(oldest, ts="2026-11-03T23:00:00+0000", request_id="oldest-marker")],
    )
    _set_mtimes(
        log_dir,
        [f"app-{oldest}.jsonl", f"app-{middle}.jsonl", f"app-{newest}.jsonl"],
    )

    rows = read_runtime_logs(log_dir, limit=20_000)
    assert len(rows) == 20_000
    markers = {row["request_id"] for row in rows}
    assert "oldest-marker" not in markers
    assert "a-14999" in markers
    assert "b-9999" in markers
    assert "b-0" not in markers

    client.app.state.settings.log_dir = str(log_dir)
    client.app.state.settings.log_output = "file"
    _login_reader(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    response = client.get(_URL, params={"limit": 200})
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert len(body) == 200
    assert body[0]["request_id"] == "a-14999"


def test_global_byte_budget_truncates_oldest_rows(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    names = [
        "99999999-9999-4999-8999-999999999999",
        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    ]
    padding = "x" * 3000
    for instance in names:
        _write_lines(
            log_dir / f"app-{instance}.jsonl",
            [
                _payload(
                    instance,
                    ts="2026-11-03T10:00:00+0000",
                    request_id=f"{instance[:3]}-{index}",
                    pad=padding,
                )
                for index in range(1100)
            ],
        )
    _set_mtimes(
        log_dir,
        [f"app-{names[2]}.jsonl", f"app-{names[1]}.jsonl", f"app-{names[0]}.jsonl"],
    )

    rows = read_runtime_logs(log_dir, limit=20_000)
    markers = {row["request_id"] for row in rows}
    assert len(rows) < 3300
    assert "999-0" in markers  # 最新实例整份可读
    assert "bbb-1099" in markers  # 最旧实例只保留较新的尾部
    assert "bbb-0" not in markers


def test_more_than_thirty_two_instances_keeps_newest(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    order: list[str] = []
    instances = [
        f"00000000-0000-4000-8000-{index:012d}" for index in range(1, 34)
    ]
    for instance in instances:
        name = f"app-{instance}.jsonl"
        _write_lines(
            log_dir / name,
            [
                _payload(
                    instance,
                    ts=f"2026-11-03T10:{instance[-2:]}:00+0000",
                    request_id=f"inst-{instance[-2:]}",
                )
            ],
        )
        order.append(name)
    _set_mtimes(log_dir, order)

    rows = read_runtime_logs(log_dir, limit=200)
    assert len(rows) == 32
    markers = {row["request_id"] for row in rows}
    assert "inst-01" not in markers
    assert "inst-33" in markers


def test_oversized_line_and_oversized_file_are_skipped(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    line_instance = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    _write_lines(
        log_dir / f"app-{line_instance}.jsonl",
        [
            _payload(line_instance, ts="2026-11-03T05:00:01+0000", request_id="short-line"),
            _payload(
                line_instance,
                ts="2026-11-03T05:00:02+0000",
                request_id="long-line",
                pad="y" * 5000,
            ),
        ],
    )
    big_instance = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
    big_file = log_dir / f"app-{big_instance}.jsonl"
    _write_lines(
        big_file,
        [_payload(big_instance, ts="2026-11-03T05:00:03+0000", request_id="big-file")],
    )
    os.truncate(big_file, 21 * 1024 * 1024)
    ok_instance = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
    _write_lines(
        log_dir / f"app-{ok_instance}.jsonl",
        [_payload(ok_instance, ts="2026-11-03T05:00:04+0000", request_id="ok-line")],
    )

    rows = read_runtime_logs(log_dir)
    markers = {row["request_id"] for row in rows}
    assert "short-line" in markers
    assert "ok-line" in markers
    assert "long-line" not in markers
    assert "big-file" not in markers
