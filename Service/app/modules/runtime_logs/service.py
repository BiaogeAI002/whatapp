"""Read-only parser for the single-process local JSON logs.

Only the two formatter-controlled files and their numeric rotations are read.
The parser never returns raw messages, URL paths, methods, exception text or
frames; it only projects an explicit summary and metadata whitelist.
"""

import json
import os
import re
import stat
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
_MAX_TOTAL_LINES = 20_000
_MAX_TOTAL_BYTES = 8 * 1024 * 1024
_MAX_LINE_BYTES = 4096
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _allowed_files(root: Path) -> list[Path]:
    real_root = root.resolve()
    if not real_root.exists() or not real_root.is_dir():
        return []
    files: list[tuple[float, str, Path]] = []
    for candidate in real_root.iterdir():
        if not _ALLOWED_FILE.match(candidate.name):
            continue
        if candidate.is_symlink():
            continue
        resolved = candidate.resolve()
        if resolved.parent != real_root:
            continue
        try:
            modified_at = candidate.stat().st_mtime
        except OSError:
            continue
        files.append((modified_at, candidate.name, candidate))
    # Summary views are incident-first: rotated files with the newest mtime are
    # scanned before older files when the global query budget is constrained.
    files.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in files]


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
        consumed_bytes = 0
        lines: list[str] = []
        read_size = min(file_stat.st_size, remaining_bytes, _MAX_BYTES)
        start = max(0, file_stat.st_size - read_size)
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            handle.seek(start)
            text = handle.read(read_size).decode("utf-8", errors="replace")
            candidates = text.splitlines(keepends=True)
            if start > 0 and candidates:
                # A mid-file seek can begin inside a JSON line; that partial
                # fragment is unsafe to parse and is discarded.
                candidates = candidates[1:]
            for line in reversed(candidates):
                encoded = line.encode("utf-8")
                if len(encoded) > _MAX_LINE_BYTES:
                    continue
                if consumed_bytes + len(encoded) > remaining_bytes:
                    break
                consumed_bytes += len(encoded)
                lines.append(line)
                if len(lines) >= remaining_lines:
                    break
        lines.reverse()
        return lines, consumed_bytes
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
    rows.sort(
        key=lambda row: (row["occurred_at"], row["component"], row["request_id"] or ""),
        reverse=True,
    )
    return rows[:limit]
