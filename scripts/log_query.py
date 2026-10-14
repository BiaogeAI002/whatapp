#!/usr/bin/env python3
"""Read and inspect the local JSON log files without exposing raw messages."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

_BACKUP = re.compile(r"^(?P<base>.+)\.(?P<number>[1-9][0-9]*)$")
_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_SAFE_FIELDS = (
    "ts", "level", "logger", "request_id", "event", "method", "path",
    "status", "duration_ms", "code", "completed", "exc",
)
_MAX_LINES = 100_000


def collect_files(log_dir: Path, base_name: str) -> list[Path]:
    """Return rotated files from oldest backup to newest, then current."""
    if not log_dir.is_dir():
        return []
    backups: list[tuple[int, Path]] = []
    for path in log_dir.iterdir():
        if not path.is_file() or path.is_symlink():
            continue
        match = _BACKUP.fullmatch(path.name)
        if match and match.group("base") == base_name:
            backups.append((int(match.group("number")), path))
    backups.sort(key=lambda item: item[0], reverse=True)
    current = log_dir / base_name
    current_files = [current] if current.is_file() and not current.is_symlink() else []
    return [path for _, path in backups] + current_files


def _iter_records(path: Path) -> Iterator[dict[str, object]]:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(value, dict):
                yield value


def load_records(log_dir: Path, base_name: str) -> Iterator[dict[str, object]]:
    for path in collect_files(log_dir, base_name):
        yield from _iter_records(path)


def _matching(record: dict[str, object], *, request_id: str | None, status: int | None,
              event: str | None, level: str | None) -> bool:
    return all((request_id is None or record.get("request_id") == request_id,
                status is None or record.get("status") == status,
                event is None or record.get("event") == event,
                level is None or record.get("level") == level))


def query_records(log_dir: Path, base_name: str, *, request_id: str | None = None,
                  status: int | None = None, event: str | None = None,
                  level: str | None = None) -> tuple[list[dict[str, object]], int]:
    records: list[dict[str, object]] = []
    bad_count = 0
    for path in collect_files(log_dir, base_name):
        try:
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    try:
                        value = json.loads(line)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        bad_count += 1
                        continue
                    if isinstance(value, dict) and _matching(
                        value, request_id=request_id, status=status, event=event, level=level
                    ):
                        records.append(value)
        except (OSError, UnicodeError):
            bad_count += 1
    return records, bad_count


def _project(record: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {}
    for field in _SAFE_FIELDS:
        if field in record:
            value = record[field]
            if field == "exc" and isinstance(value, dict):
                result[field] = {
                    key: value[key] for key in ("type", "frames") if key in value
                }
            elif field != "exc":
                result[field] = value
    return result


def _emit(records: Iterable[dict[str, object]], bad_count: int) -> None:
    for record in records:
        print(json.dumps(_project(record), ensure_ascii=False, separators=(",", ":")))
    if bad_count:
        print(f"skipped {bad_count} invalid log line(s)", file=sys.stderr)


def _load_log_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env_path = Path("/home/agent/.local/share/wa-dev/development.env")
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            normalized = line.removeprefix("export ")
            if normalized.startswith("LOG_DIR="):
                return Path(normalized.partition("=")[2].strip().strip('"\''))
    return Path("runtime/logs")


def _status(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("status must be an integer") from exc
    if not 100 <= parsed <= 599:
        raise argparse.ArgumentTypeError("status must be between 100 and 599")
    return parsed


def _check(log_dir: Path) -> int:
    problems: list[str] = []
    if not log_dir.exists():
        return 0
    if not log_dir.is_dir() or log_dir.is_symlink():
        problems.append("log directory is not a regular directory")
    elif log_dir.stat().st_mode & 0o077:
        problems.append("log directory permissions are broader than 0700")
    for base in ("app.jsonl", "error.jsonl"):
        for path in collect_files(log_dir, base):
            if path.stat().st_mode & 0o177:
                problems.append(f"{path.name} permissions are broader than 0600")
            try:
                with path.open(encoding="utf-8") as stream:
                    for line_number, line in enumerate(stream, 1):
                        if not line.strip():
                            continue
                        try:
                            value = json.loads(line)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            problems.append(f"{path.name}:{line_number} contains invalid JSON")
                            continue
                        if not isinstance(value, dict):
                            problems.append(f"{path.name}:{line_number} is not a JSON object")
                            continue
                        if "request_id" in value and not isinstance(value["request_id"], str):
                            problems.append(f"{path.name}:{line_number} has invalid request_id")
                        if "event" in value and not isinstance(value["event"], str):
                            problems.append(f"{path.name}:{line_number} has invalid event")
                        if "status" in value and not isinstance(value["status"], int):
                            problems.append(f"{path.name}:{line_number} has invalid status")
            except OSError:
                problems.append(f"{path.name} is not readable")
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wa-logs")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("tail", "errors"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--lines", type=int, default=20)
        sub.add_argument("--log-dir")
    request = subparsers.add_parser("request")
    request.add_argument("request_id")
    request.add_argument("--log-dir")
    search = subparsers.add_parser("search")
    search.add_argument("--event")
    search.add_argument("--status", type=_status)
    search.add_argument("--level", choices=sorted(_LEVELS))
    search.add_argument("--request-id")
    search.add_argument("--log-dir")
    check = subparsers.add_parser("check")
    check.add_argument("--log-dir")
    args = parser.parse_args(argv)
    log_dir = _load_log_dir(args.log_dir)
    if args.command == "check":
        return _check(log_dir)
    if args.command == "tail":
        if args.lines < 0 or args.lines > _MAX_LINES:
            parser.error("--lines must be between 0 and 100000")
        records, bad = query_records(log_dir, "app.jsonl")
        _emit(records[-args.lines:] if args.lines else [], bad)
        return 0
    base = "error.jsonl" if args.command == "errors" else "app.jsonl"
    if args.command == "errors":
        if args.lines < 0 or args.lines > _MAX_LINES:
            parser.error("--lines must be between 0 and 100000")
        records, bad = query_records(log_dir, base, level=None)
        _emit(records[-args.lines:] if args.lines else [], bad)
    elif args.command == "request":
        records, bad = query_records(log_dir, base, request_id=args.request_id)
        _emit(records, bad)
    else:
        records, bad = query_records(
            log_dir, base, request_id=args.request_id, status=args.status,
            event=args.event, level=args.level
        )
        _emit(records, bad)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
