"""Unit tests for the read-only runtime log parser."""

import json
from pathlib import Path

from app.modules.runtime_logs import service
from app.modules.runtime_logs.service import read_runtime_logs


_INSTANCE = "11111111-1111-4111-8111-111111111111"
_APP_FILE = f"app-{_INSTANCE}.jsonl"
_ERROR_FILE = f"error-{_INSTANCE}.jsonl"


def _line(payload: dict) -> str:
    payload = {"instance_id": _INSTANCE, **payload}
    return json.dumps(payload, ensure_ascii=False)


def test_reads_whitelist_and_skips_malformed_lines(tmp_path: Path):
    (tmp_path / _APP_FILE).write_text(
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
    (tmp_path / _ERROR_FILE).write_text(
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
    (tmp_path / _APP_FILE).write_text(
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
    (root / _APP_FILE).symlink_to(outside)
    (root / "unexpected.log").write_text("{}", encoding="utf-8")

    assert read_runtime_logs(root) == []


def test_unknown_event_summary_is_fixed(tmp_path: Path):
    (tmp_path / _APP_FILE).write_text(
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
    (tmp_path / f"{_APP_FILE}.1").write_text(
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
    (tmp_path / f"{_ERROR_FILE}.2").write_text(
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
    (tmp_path / f"{_APP_FILE}.10").write_text(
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
    (tmp_path / _APP_FILE).write_text(
        _line(
            {
                "ts": "2026-11-03T05:00:02+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "newest",
            }
        )
        + "\n"
        + _line(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "older",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    rows = read_runtime_logs(tmp_path)

    assert len(rows) == 1


def test_latest_lines_survive_when_file_exceeds_byte_budget(
    monkeypatch,
    tmp_path: Path,
):
    monkeypatch.setattr(service, "_MAX_TOTAL_BYTES", 220)
    lines = []
    for index in range(1, 4):
        lines.append(
            _line(
                {
                    "ts": f"2026-11-03T05:00:0{index}+0000",
                    "level": "INFO",
                    "logger": "app.core.request_logging",
                    "event": "http_access",
                    "request_id": f"req-{index}",
                    "status": 200,
                }
            )
        )
    (tmp_path / _APP_FILE).write_text("\n".join(lines) + "\n")

    rows = read_runtime_logs(tmp_path)

    assert rows[0]["request_id"] == "req-3"


def test_invalid_timestamp_and_untrusted_text_fields_are_omitted(tmp_path: Path):
    records = [
        {
            "ts": "not-a-date",
            "level": "INFO",
            "logger": "app.core.request_logging",
            "event": "http_access",
            "request_id": "invalid-time",
        },
        {
            "ts": "2026-11-03T05:00:02+0000",
            "level": "INFO",
            "logger": "untrusted\nlogger",
            "event": "http_access",
            "request_id": "invalid-component",
        },
        {
            "ts": "2026-11-03T05:00:03+0000",
            "level": "INFO",
            "logger": "app.core.request_logging",
            "event": "unknown event",
            "request_id": "bad request id",
            "code": "TOO-LONG-" + "X" * 200,
        },
    ]
    (tmp_path / _APP_FILE).write_text(
        "\n".join(_line(record) for record in records) + "\n"
    )

    rows = read_runtime_logs(tmp_path)

    assert len(rows) == 1
    assert rows[0]["event"] == ""
    assert rows[0]["request_id"] is None
    assert rows[0]["metadata"] == {}
