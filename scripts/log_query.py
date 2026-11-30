#!/usr/bin/env python3
"""Read and inspect the local JSON log files without exposing raw messages.

Default layout is per-instance (F21.01-H): `app-<uuid>.jsonl` /
`error-<uuid>.jsonl` plus numeric rotations. A line is emitted only when the
record's `instance_id` equals the UUID in its file name. Old `app.jsonl` /
`error.jsonl` files are *not* read by default; `--legacy-layout` opts into them
and marks every emitted record as legacy, because those files may predate the
current process start.

Capacity bounds mirror the API reader: max 32 instances by newest file mtime,
global 20000 lines / 8 MiB, single file 20 MiB, single line 4096 bytes.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

_SERVICE_ROOT = Path(__file__).resolve().parents[1] / "Service"
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from app.modules.runtime_logs import (
    service as runtime_logs,  # type: ignore[import-untyped]
)

_BACKUP = re.compile(r"^(?P<base>.+)\.(?P<number>[1-9][0-9]*)$")
_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_SAFE_FIELDS = (
    "ts", "level", "logger", "request_id", "event", "method", "path",
    "status", "duration_ms", "code", "completed", "exc",
)
_MAX_LINES = 100_000
# CLI 不知道运行配置里的 log_backup_count，按可用轮转读取，容量上界仍与 API 相同。
_CLI_BACKUP_LIMIT = 999
_LEGACY_NOTE = (
    "legacy-layout: reading app.jsonl/error.jsonl (pre-F21.01-H files); "
    "these may predate the current process start"
)


# ---- legacy layout helpers (only used with --legacy-layout) ----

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
    """Legacy-layout query (pre-F21.01-H files)."""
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


# ---- per-instance layout (default, F21.01-H) ----

def iter_instance_records(
    log_dir: Path,
) -> tuple[list[dict[str, object]], int]:
    """Read bounded instances/files and keep only file-name-bound records."""

    root = Path(log_dir)
    grouped = runtime_logs._instance_files(root, _CLI_BACKUP_LIMIT)
    remaining_lines = runtime_logs._MAX_TOTAL_LINES
    remaining_bytes = runtime_logs._MAX_TOTAL_BYTES
    records: list[dict[str, object]] = []
    bad_count = 0
    for instance in runtime_logs._ordered_instances(grouped):
        if remaining_lines <= 0 or remaining_bytes <= 0:
            break
        for stream in ("app", "error"):
            files = sorted(grouped[instance][stream], key=lambda item: item[1])
            for path, _rotation in files:
                if remaining_lines <= 0 or remaining_bytes <= 0:
                    break
                try:
                    lines, consumed_bytes = runtime_logs._read_lines(
                        path,
                        remaining_bytes=remaining_bytes,
                        remaining_lines=remaining_lines,
                    )
                except OSError:
                    bad_count += 1
                    continue
                remaining_bytes -= consumed_bytes
                remaining_lines -= len(lines)
                for line in lines:
                    try:
                        value = json.loads(line)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        bad_count += 1
                        continue
                    if not isinstance(value, dict):
                        bad_count += 1
                        continue
                    # 可核验来源：记录内 instance_id 必须与文件名的 UUID 逐字相同。
                    if value.get("instance_id") != instance:
                        bad_count += 1
                        continue
                    record = dict(value)
                    record["instance_id"] = instance
                    record["stream"] = stream
                    records.append(record)
    records.sort(key=lambda record: str(record.get("ts", "")))
    return records, bad_count


def query_instance_records(
    log_dir: Path,
    *,
    stream: str | None = None,
    request_id: str | None = None,
    status: int | None = None,
    event: str | None = None,
    level: str | None = None,
) -> tuple[list[dict[str, object]], int]:
    records, bad_count = iter_instance_records(log_dir)
    return [
        record
        for record in records
        if (stream is None or record.get("stream") == stream)
        and _matching(record, request_id=request_id, status=status, event=event, level=level)
    ], bad_count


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
    for field in ("instance_id", "stream"):
        value = record.get(field)
        if isinstance(value, str) and value:
            result[field] = value
    return result


def _emit(
    records: Iterable[dict[str, object]],
    bad_count: int,
    *,
    legacy: bool = False,
) -> None:
    if legacy:
        print(_LEGACY_NOTE, file=sys.stderr)
    for record in records:
        payload = _project(record)
        if legacy:
            payload["legacy_layout"] = True
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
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


def _file_problems(path: Path, *, bound_instance: str | None) -> list[str]:
    problems: list[str] = []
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
                if bound_instance is not None and value.get("instance_id") != bound_instance:
                    problems.append(
                        f"{path.name}:{line_number} instance_id missing or mismatched"
                    )
                for field, expected in (
                    ("request_id", str),
                    ("event", str),
                    ("status", int),
                ):
                    if field in value and not isinstance(value[field], expected):
                        problems.append(f"{path.name}:{line_number} has invalid {field}")
    except OSError:
        problems.append(f"{path.name} is not readable")
    return problems


def _directory_problems(log_dir: Path) -> list[str]:
    if not log_dir.exists():
        return []
    if not log_dir.is_dir() or log_dir.is_symlink():
        return ["log directory is not a regular directory"]
    if log_dir.stat().st_mode & 0o077:
        return ["log directory permissions are broader than 0700"]
    return []


def _check_instances(log_dir: Path) -> int:
    problems = _directory_problems(log_dir)
    if log_dir.exists() and log_dir.is_dir() and not log_dir.is_symlink():
        grouped = runtime_logs._instance_files(Path(log_dir), _CLI_BACKUP_LIMIT)
        for instance, streams in grouped.items():
            for files in streams.values():
                for path, _rotation in files:
                    problems.extend(_file_problems(path, bound_instance=instance))
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def _check(log_dir: Path) -> int:
    """Legacy-layout check (pre-F21.01-H files)."""
    problems = _directory_problems(log_dir)
    if log_dir.exists() and log_dir.is_dir() and not log_dir.is_symlink():
        for base in ("app.jsonl", "error.jsonl"):
            for path in collect_files(log_dir, base):
                problems.extend(_file_problems(path, bound_instance=None))
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def _add_layout_flags(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--log-dir")
    sub.add_argument(
        "--legacy-layout",
        action="store_true",
        help="read pre-F21.01-H app.jsonl/error.jsonl (marked as legacy)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wa-logs")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("tail", "errors"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--lines", type=int, default=20)
        _add_layout_flags(sub)
    request = subparsers.add_parser("request")
    request.add_argument("request_id")
    _add_layout_flags(request)
    search = subparsers.add_parser("search")
    search.add_argument("--event")
    search.add_argument("--status", type=_status)
    search.add_argument("--level", choices=sorted(_LEVELS))
    search.add_argument("--request-id")
    _add_layout_flags(search)
    check = subparsers.add_parser("check")
    _add_layout_flags(check)
    args = parser.parse_args(argv)
    log_dir = _load_log_dir(args.log_dir)
    if args.command == "check":
        return _check(log_dir) if args.legacy_layout else _check_instances(log_dir)
    if args.command in ("tail", "errors") and not 0 <= args.lines <= _MAX_LINES:
        parser.error("--lines must be between 0 and 100000")

    if args.legacy_layout:
        base = "error.jsonl" if args.command == "errors" else "app.jsonl"
        if args.command in ("tail", "errors"):
            records, bad = query_records(log_dir, base)
            records = records[-args.lines:] if args.lines else []
        elif args.command == "request":
            records, bad = query_records(
                log_dir, base, request_id=args.request_id
            )
        else:
            records, bad = query_records(
                log_dir, base, request_id=args.request_id, status=args.status,
                event=args.event, level=args.level,
            )
        _emit(records, bad, legacy=True)
        return 0

    stream = "error" if args.command == "errors" else "app"
    if args.command in ("tail", "errors"):
        records, bad = query_instance_records(log_dir, stream=stream)
        records = records[-args.lines:] if args.lines else []
    elif args.command == "request":
        records, bad = query_instance_records(
            log_dir, stream=stream, request_id=args.request_id
        )
    else:
        records, bad = query_instance_records(
            log_dir, stream=stream, request_id=args.request_id, status=args.status,
            event=args.event, level=args.level,
        )
    _emit(records, bad)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
