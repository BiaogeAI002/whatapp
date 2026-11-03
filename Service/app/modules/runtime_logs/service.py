"""Read-only parser for the single-process local JSON logs.

Only the two formatter-controlled files and their numeric rotations are read.
The parser never returns raw messages, URL paths, methods, exception text or
frames; it only projects an explicit summary and metadata whitelist.
"""

import json
import os
import re
from pathlib import Path
from typing import Any

_ALLOWED_FILE = re.compile(r"^(app|error)\.jsonl(?:\.([1-9]))?$")
_LEVELS = {"INFO": "info", "WARNING": "warning", "ERROR": "error", "CRITICAL": "error"}
_SUMMARIES = {
    "http_access": "HTTP request finished",
    "business_error": "Business request rejected",
    "validation_error": "Request validation failed",
    "http_error": "HTTP request rejected",
    "unhandled_error": "Unhandled request failure",
}
_METADATA_KEYS = {"status", "duration_ms", "code", "completed"}
_MAX_LINES = 10_000
_MAX_BYTES = 20 * 1024 * 1024


def _allowed_files(root: Path) -> list[Path]:
    real_root = root.resolve()
    if not real_root.exists() or not real_root.is_dir():
        return []
    files: list[Path] = []
    for candidate in real_root.iterdir():
        if not _ALLOWED_FILE.match(candidate.name):
            continue
        if candidate.is_symlink():
            continue
        resolved = candidate.resolve()
        if resolved.parent != real_root:
            continue
        files.append(candidate)
    return files


def _read_lines(path: Path) -> list[str]:
    stat = path.stat()
    if stat.st_size > _MAX_BYTES:
        return []
    lines: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for index, line in enumerate(handle):
            if index >= _MAX_LINES:
                break
            if len(line) > 4096:
                continue
            lines.append(line)
    return lines


def _parse_line(line: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    level = _LEVELS.get(str(payload.get("level", "")).upper())
    if level is None:
        return None
    event = payload.get("event")
    event = event if isinstance(event, str) else ""
    summary = _SUMMARIES.get(event, "Unstructured log message omitted")
    metadata: dict[str, Any] = {}
    for key in _METADATA_KEYS:
        if key in payload and isinstance(payload[key], (str, int, float, bool)):
            metadata[key] = payload[key]
    exc = payload.get("exc")
    if isinstance(exc, dict) and isinstance(exc.get("type"), str):
        metadata["exc_type"] = exc["type"]
    request_id = payload.get("request_id")
    return {
        "occurred_at": str(payload.get("ts", "")),
        "level": level,
        "event": event,
        "component": str(payload.get("logger", "external")),
        "request_id": request_id if isinstance(request_id, str) else None,
        "summary": summary,
        "metadata": metadata,
    }


def read_runtime_logs(
    log_dir: str | os.PathLike[str],
    *,
    level: str | None = None,
    component: str | None = None,
    event: str | None = None,
    request_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    root = Path(log_dir)
    rows: list[dict[str, Any]] = []
    for path in _allowed_files(root):
        for line in _read_lines(path):
            row = _parse_line(line)
            if row is None:
                continue
            if level is not None and row["level"] != level:
                continue
            if component is not None and row["component"] != component:
                continue
            if event is not None and row["event"] != event:
                continue
            if request_id is not None and row["request_id"] != request_id:
                continue
            rows.append(row)
    rows.sort(key=lambda row: (row["occurred_at"],), reverse=True)
    return rows[:limit]
