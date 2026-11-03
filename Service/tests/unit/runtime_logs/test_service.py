"""Unit tests for the read-only runtime log parser."""

import json
import os
from pathlib import Path

from app.modules.runtime_logs import service
from app.modules.runtime_logs.service import read_runtime_logs


def _line(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def test_reads_whitelist_and_skips_malformed_lines(tmp_path: Path):
    (tmp_path / "app.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "req-1",
                "method": "GET",
                "path": "/api/v1/secret",
                "status": 200,
                "duration_ms": 12,
                "code": None,
                "completed": True,
                "msg": "HTTP request finished",
            }
        )
        + "\n"
        + "not-json\n",
        encoding="utf-8",
    )

    rows = read_runtime_logs(tmp_path)

    assert len(rows) == 1
    row = rows[0]
    assert row["occurred_at"] == "2026-11-03T05:00:01+0000"
    assert row["level"] == "info"
    assert row["component"] == "app.core.request_logging"
    assert row["event"] == "http_access"
    assert row["request_id"] == "req-1"
    assert row["summary"] == "HTTP request finished"
    assert row["metadata"] == {
        "status": 200,
        "duration_ms": 12,
        "completed": True,
    }
    assert "path" not in row
    assert "method" not in row
    assert "msg" not in row


def test_newest_first_filters_and_limit(tmp_path: Path):
    (tmp_path / "error.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:02+0000",
                "level": "ERROR",
                "logger": "app.core.errors",
                "event": "unhandled_error",
                "request_id": "req-2",
                "status": 500,
                "code": "INTERNAL",
                "exc": {"type": "ValueError"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "app.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "WARNING",
                "logger": "app.core.errors",
                "event": "business_error",
                "request_id": "req-1",
                "status": 409,
                "code": "STATE_CONFLICT",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    rows = read_runtime_logs(tmp_path, level="warning", event="business_error")
    assert [row["request_id"] for row in rows] == ["req-1"]

    error_rows = read_runtime_logs(tmp_path, level="error")
    assert error_rows[0]["metadata"] == {
        "status": 500,
        "code": "INTERNAL",
        "exc_type": "ValueError",
    }

    assert read_runtime_logs(tmp_path, limit=1)[0]["request_id"] == "req-2"


def test_symlink_and_unallowed_files_are_ignored(tmp_path: Path):
    root = tmp_path / "logs"
    root.mkdir()
    outside = tmp_path / "outside.jsonl"
    outside.write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "outside",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "app.jsonl").symlink_to(outside)
    (root / "unexpected.log").write_text("{}", encoding="utf-8")

    assert read_runtime_logs(root) == []


def test_unknown_event_summary_is_fixed(tmp_path: Path):
    (tmp_path / "app.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "INFO",
                "logger": "external",
                "request_id": "req-3",
                "msg": "raw secret",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rows = read_runtime_logs(tmp_path)
    assert rows[0]["summary"] == "Unstructured log message omitted"
    assert rows[0]["event"] == ""
    assert rows[0]["metadata"] == {}


def test_numeric_rotations_are_read_and_out_of_range_sibling_is_ignored(tmp_path: Path):
    (tmp_path / "app.jsonl.1").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:02+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "rotated-app",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "error.jsonl.2").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:03+0000",
                "level": "ERROR",
                "logger": "app.core.errors",
                "event": "unhandled_error",
                "request_id": "rotated-error",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "app.jsonl.10").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:04+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "ignored-ten",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    rows = read_runtime_logs(tmp_path)

    assert {row["request_id"] for row in rows} == {
        "rotated-app",
        "rotated-error",
    }


def test_global_line_budget_caps_total_scan(
    monkeypatch,
    tmp_path: Path,
):
    monkeypatch.setattr(service, "_MAX_TOTAL_LINES", 1)
    (tmp_path / "app.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "older",
            }
        )
        + "\n"
        + _line(
            {
                "ts": "2026-11-03T05:00:02+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "newest",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    rows = read_runtime_logs(tmp_path)

    assert len(rows) == 1
    assert rows[0]["request_id"] == "newest"


def test_global_budget_prefers_newest_file(
    monkeypatch,
    tmp_path: Path,
):
    monkeypatch.setattr(service, "_MAX_TOTAL_LINES", 1)
    old_path = tmp_path / "app.jsonl"
    new_path = tmp_path / "error.jsonl"
    old_path.write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:00+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "old-file",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    new_path.write_text(
        _line(
            {
                "ts": "2026-11-03T05:59:59+0000",
                "level": "ERROR",
                "logger": "app.core.errors",
                "event": "unhandled_error",
                "request_id": "new-file",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    os.utime(old_path, (1, 1))
    os.utime(new_path, (2, 2))

    rows = read_runtime_logs(tmp_path)

    assert [row["request_id"] for row in rows] == ["new-file"]


def test_same_timestamp_uses_stable_component_and_request_ordering(tmp_path: Path):
    (tmp_path / "app.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "req-a",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "error.jsonl").write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "ERROR",
                "logger": "app.core.errors",
                "event": "unhandled_error",
                "request_id": "req-b",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    rows = read_runtime_logs(tmp_path)

    assert [row["request_id"] for row in rows] == ["req-a", "req-b"]
