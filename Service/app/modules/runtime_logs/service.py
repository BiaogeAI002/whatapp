"""Read-only parser for the single-process local JSON logs.

Only the two formatter-controlled files and their numeric rotations are read.
The parser never returns raw messages, URL paths, methods, exception text or
frames; it only projects an explicit summary and metadata whitelist.
"""

import json
import os
import re
import stat
from datetime import datetime
from pathlib import Path
from typing import Any

_ALLOWED_FILE = re.compile(r"^(app|error)\.jsonl(?:\.([1-9]))?$")
_COMPONENT = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_METADATA_STRING = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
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
_MAX_TOTAL_LINES = 20_000
_MAX_TOTAL_BYTES = 8 * 1024 * 1024
_MAX_LINE_BYTES = 4096
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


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


def _read_lines(
    path: Path,
    *,
    remaining_bytes: int,
    remaining_lines: int,
) -> tuple[list[str], int]:
    if remaining_bytes <= 0 or remaining_lines <= 0:
        return [], 0
    flags = os.O_RDONLY | _O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        file_stat = os.fstat(fd)
        if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_size > _MAX_BYTES:
            return [], 0
        read_size = min(file_stat.st_size, remaining_bytes)
        offset = file_stat.st_size - read_size
        os.lseek(fd, offset, os.SEEK_SET)
        chunks: list[bytes] = []
        remaining = read_size
        while remaining:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        if offset > 0:
            boundary = raw.find(b"\n")
            if boundary < 0:
                return [], read_size - remaining
            raw = raw[boundary + 1 :]
        lines: list[str] = []
        for encoded in reversed(raw.splitlines()):
            if len(lines) >= remaining_lines:
                break
            if len(encoded) > _MAX_LINE_BYTES:
                continue
            lines.append(encoded.decode("utf-8", errors="replace"))
        return lines, read_size - remaining
    finally:
        if fd >= 0:
            os.close(fd)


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
    occurred_at = payload.get("ts")
    if not isinstance(occurred_at, str):
        return None
    try:
        datetime.strptime(occurred_at, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None
    component = payload.get("logger")
    if not isinstance(component, str) or _COMPONENT.fullmatch(component) is None:
        return None
    event = payload.get("event")
    event = event if isinstance(event, str) and event in _SUMMARIES else ""
    summary = _SUMMARIES.get(event, "Unstructured log message omitted")
    metadata: dict[str, Any] = {}
    for key in _METADATA_KEYS:
        value = payload.get(key)
        if key in {"status", "duration_ms"} and type(value) is int:
            metadata[key] = value
        elif key == "completed" and type(value) is bool:
            metadata[key] = value
        elif key == "code" and isinstance(value, str) and _METADATA_STRING.fullmatch(value):
            metadata[key] = value
    exc = payload.get("exc")
    exc_type = exc.get("type") if isinstance(exc, dict) else None
    if isinstance(exc_type, str) and _METADATA_STRING.fullmatch(exc_type):
        metadata["exc_type"] = exc_type
    request_id = payload.get("request_id")
    request_id = (
        request_id
        if isinstance(request_id, str) and _REQUEST_ID.fullmatch(request_id)
        else None
    )
    return {
        "occurred_at": occurred_at,
        "level": level,
        "event": event,
        "component": component,
        "request_id": request_id,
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
    remaining_lines = _MAX_TOTAL_LINES
    remaining_bytes = _MAX_TOTAL_BYTES
    for path in _allowed_files(root):
        lines, consumed_bytes = _read_lines(
            path,
            remaining_bytes=remaining_bytes,
            remaining_lines=remaining_lines,
        )
        remaining_bytes -= consumed_bytes
        remaining_lines -= len(lines)
        for line in lines:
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
