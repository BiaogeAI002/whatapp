import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.log_query import collect_files, load_records, query_records  # noqa: E402


def write(path: Path, records: list[dict], *, bad: str | None = None):
    path.write_text(
        "\n".join(json.dumps(record) for record in records) + (f"\n{bad}\n" if bad else "\n")
    )


def test_rotation_files_are_read_newest_backup_to_oldest_current_last(tmp_path):
    write(tmp_path / "app.jsonl.10", [{"request_id": "10"}])
    write(tmp_path / "app.jsonl.2", [{"request_id": "2"}])
    write(tmp_path / "app.jsonl", [{"request_id": "0"}])
    assert [path.name for path in collect_files(tmp_path, "app.jsonl")] == [
        "app.jsonl.10",
        "app.jsonl.2",
        "app.jsonl",
    ]
    assert [record["request_id"] for record in load_records(tmp_path, "app.jsonl")] == [
        "10",
        "2",
        "0",
    ]


def test_query_filters_exact_request_event_status_and_level(tmp_path):
    write(
        tmp_path / "app.jsonl",
        [
            {"event": "http_access", "request_id": "r1", "status": 500, "level": "ERROR"},
            {"event": "http_access", "request_id": "r2", "status": 200, "level": "INFO"},
        ],
    )
    records, bad = query_records(
        tmp_path, "app.jsonl", request_id="r1", status=500, event="http_access", level="ERROR"
    )
    assert bad == 0
    assert records == [
        {"event": "http_access", "request_id": "r1", "status": 500, "level": "ERROR"}
    ]


def test_bad_json_is_counted_without_returning_raw_content(tmp_path):
    write(
        tmp_path / "error.jsonl",
        [{"event": "business_error", "request_id": "r1"}],
        bad="SECRET-DONT-ECHO",
    )
    records, bad = query_records(tmp_path, "error.jsonl")
    assert records == [{"event": "business_error", "request_id": "r1"}]
    assert bad == 1


def test_cli_check_reports_permission_and_bad_line(tmp_path):
    write(
        tmp_path / "app.jsonl",
        [{"event": "http_access", "request_id": "r1", "status": 200, "level": "INFO"}],
        bad="not-json",
    )
    os.chmod(tmp_path, 0o700)
    result = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "scripts/log_query.py"),
            "check",
            "--legacy-layout",
            "--log-dir",
            str(tmp_path),
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 1
    assert "not-json" not in result.stderr + result.stdout


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts/log_query.py"), *args],
        text=True,
        capture_output=True,
    )


def _instance_record(instance: str, request_id: str) -> dict:
    return {
        "ts": "2026-11-03T05:00:01+0000",
        "instance_id": instance,
        "level": "INFO",
        "logger": "app.core.request_logging",
        "event": "http_access",
        "request_id": request_id,
        "status": 200,
    }


def test_cli_default_layout_reads_instances_and_ignores_legacy(tmp_path):
    instance = "11111111-1111-4111-8111-111111111111"
    write(tmp_path / f"app-{instance}.jsonl", [_instance_record(instance, "fresh")])
    write(tmp_path / "app.jsonl", [{"request_id": "legacy", "event": "http_access"}])

    default = _run_cli("tail", "--log-dir", str(tmp_path))
    assert default.returncode == 0, default.stderr
    rows = [json.loads(line) for line in default.stdout.splitlines() if line.strip()]
    assert [row["request_id"] for row in rows] == ["fresh"]
    assert rows[0]["instance_id"] == instance
    assert rows[0]["stream"] == "app"

    legacy = _run_cli("tail", "--legacy-layout", "--log-dir", str(tmp_path))
    assert legacy.returncode == 0, legacy.stderr
    legacy_rows = [json.loads(line) for line in legacy.stdout.splitlines() if line.strip()]
    assert [row["request_id"] for row in legacy_rows] == ["legacy"]


def test_cli_legacy_layout_marks_old_records_as_legacy(tmp_path):
    write(tmp_path / "app.jsonl", [{"request_id": "old", "event": "http_access"}])

    default = _run_cli("tail", "--log-dir", str(tmp_path))
    assert default.returncode == 0, default.stderr
    assert [line for line in default.stdout.splitlines() if line.strip()] == []

    marked = _run_cli("tail", "--legacy-layout", "--log-dir", str(tmp_path))
    assert marked.returncode == 0, marked.stderr
    assert "legacy-layout" in marked.stderr
    assert "may predate the current process start" in marked.stderr
    rows = [json.loads(line) for line in marked.stdout.splitlines() if line.strip()]
    assert len(rows) == 1
    assert rows[0]["request_id"] == "old"
    assert rows[0]["legacy_layout"] is True
