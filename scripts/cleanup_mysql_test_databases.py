#!/usr/bin/env python3
"""Safely report (or explicitly remove) stale *_test MySQL schema directories.

Default mode is a read-only dry-run.  A schema is eligible only when no file or
目录 entry under it changed in the configured age window and MySQL reports no
active session whose current database is that schema.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

SCHEMA_RE = re.compile(r"^[^/]+_test$")
DEFAULT_CONTAINER = "infra-mysql-1"


@dataclass(frozen=True)
class Schema:
    name: str
    path: Path
    allocated_bytes: int
    latest_metadata: float


def _metadata(path: Path) -> tuple[int, float]:
    total = 0
    latest = 0.0
    for root, dirs, files in os.walk(path, followlinks=False):
        root_path = Path(root)
        entries = [root_path, *(root_path / n for n in (*dirs, *files))]
        for entry in entries:
            try:
                st = entry.lstat()
            except FileNotFoundError:
                continue
            if entry.is_symlink():
                continue
            total += st.st_blocks * 512
            latest = max(latest, st.st_mtime, st.st_ctime)
    return total, latest


def scan(root: Path, cutoff: float) -> list[Schema]:
    if not root.is_dir() or root.is_symlink():
        raise ValueError(f"schema root is not a real directory: {root}")
    result: list[Schema] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.is_symlink() or not SCHEMA_RE.fullmatch(entry.name):
            continue
        allocated, latest = _metadata(entry)
        if latest < cutoff:
            result.append(Schema(entry.name, entry, allocated, latest))
    return result


def docker_mount_source(container: str) -> Path:
    proc = subprocess.run(
        ["docker", "inspect", container], check=True, capture_output=True, text=True
    )
    data = json.loads(proc.stdout)[0]
    for mount in data.get("Mounts", []):
        if mount.get("Destination") == "/var/lib/mysql" and mount.get("Type") == "volume":
            return Path(mount["Source"])
    raise RuntimeError(f"{container} has no volume mounted at /var/lib/mysql")


def _mysql_query(container: str, user: str, query: str) -> list[str]:
    env = os.environ.copy()
    if "MYSQL_PWD" not in env:
        raise RuntimeError("MYSQL_PWD must be provided through the environment; refusing to ask or print a password")
    proc = subprocess.run(
        ["docker", "exec", "-e", "MYSQL_PWD", "-i", container, "mysql", "--batch", "--skip-column-names", "--user", user, "-e", query],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def active_databases(container: str, user: str, offline: set[str] | None = None, inside_container: bool = False) -> set[str]:
    if offline is not None:
        return offline
    return {
        line for line in _mysql_query(
            container,
            user,
            "SELECT COALESCE(DB,'') FROM information_schema.PROCESSLIST WHERE DB IS NOT NULL;",
        )
        if SCHEMA_RE.fullmatch(line)
    }


def existing_databases(container: str, user: str) -> set[str]:
    return {
        line for line in _mysql_query(
            container,
            user,
            "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA;",
        )
        if SCHEMA_RE.fullmatch(line)
    }


def scan_container(container: str, cutoff: float) -> list[Schema]:
    """Scan the datadir from inside the container; host volume paths may be hidden."""
    script = r'''set -eu
for d in /var/lib/mysql/*_test; do
  [ -d "$d" ] || continue
  case "$(basename "$d")" in *_test) ;; *) continue ;; esac
  find "$d" -xdev ! -type l -exec stat -c '%b %Y %Z' {} + |
    awk -v schema="$(basename "$d")" 'BEGIN { blocks=0; latest=0 }
      { blocks += $1; if ($2 > latest) latest=$2; if ($3 > latest) latest=$3 }
      END { printf "%s\t%d\t%d\n", schema, blocks * 512, latest }'
done
'''
    env = os.environ.copy()
    if "MYSQL_PWD" not in env:
        raise RuntimeError("MYSQL_PWD must be provided through the environment; refusing to scan")
    proc = subprocess.run(
        ["docker", "exec", "-e", "MYSQL_PWD", "-i", container, "sh", "-c", script],
        check=True, capture_output=True, text=True, env=env,
    )
    result: list[Schema] = []
    for line in proc.stdout.splitlines():
        name, allocated, latest = line.split("\t")
        if SCHEMA_RE.fullmatch(name) and float(latest) < cutoff:
            result.append(Schema(name, Path("/var/lib/mysql") / name, int(allocated), float(latest)))
    return sorted(result, key=lambda item: item.name)


def print_candidates(candidates: Iterable[Schema], active: set[str], cutoff: float) -> None:
    print(f"cutoff_epoch={cutoff:.3f}")
    print("schema\tallocated_bytes\tactive_connection\taction")
    for item in candidates:
        is_active = item.name in active
        action = "skip-active" if is_active else "eligible"
        print(f"{item.name}\t{item.allocated_bytes}\t{str(is_active).lower()}\t{action}")


def main() -> int:
    parser = argparse.ArgumentParser(description="dry-run stale *_test schema cleanup")
    parser.add_argument("--container", default=DEFAULT_CONTAINER)
    parser.add_argument("--mysql-user", default="root")
    parser.add_argument("--older-than-hours", type=float, default=24.0)
    parser.add_argument("--root", type=Path, help="explicit mounted datadir (for reviewed offline runs)")
    parser.add_argument("--offline-active", action="append", default=[], help="synthetic active schema for offline dry-run testing only")
    parser.add_argument("--apply", action="store_true", help="delete eligible schema directories; default is report only")
    args = parser.parse_args()
    if args.older_than_hours <= 0:
        parser.error("--older-than-hours must be positive")

    cutoff = time.time() - args.older_than_hours * 3600
    root = args.root.resolve() if args.root else None
    candidates = scan(root, cutoff) if root else scan_container(args.container, cutoff)
    offline_active = set(args.offline_active) if args.root else None
    if offline_active is not None and any(not SCHEMA_RE.fullmatch(name) for name in offline_active):
        parser.error("--offline-active must match *_test")
    active = active_databases(args.container, args.mysql_user, offline_active)
    print_candidates(candidates, active, cutoff)
    eligible = [item for item in candidates if item.name not in active]
    print(f"eligible_count={len(eligible)} eligible_allocated_bytes={sum(x.allocated_bytes for x in eligible)}")
    if not args.apply:
        print("DRY_RUN: no directories changed")
        return 0
    if offline_active is not None:
        parser.error("--apply cannot be combined with --root/--offline-active")

    # One destructive round: scan, immediately re-scan for stability, then check
    # PROCESSLIST. Any change aborts the whole round before the first DROP.
    first_scan = scan(root, cutoff) if root else scan_container(args.container, cutoff)
    second_scan = scan(root, cutoff) if root else scan_container(args.container, cutoff)
    first_by_name = {item.name: item for item in first_scan}
    second_by_name = {item.name: item for item in second_scan}
    if set(first_by_name) != set(second_by_name):
        added = sorted(set(second_by_name) - set(first_by_name))
        removed = sorted(set(first_by_name) - set(second_by_name))
        raise RuntimeError(f"refusing apply: scan set changed; added={added} removed={removed}")
    changed = sorted(
        name for name in first_by_name
        if first_by_name[name].allocated_bytes != second_by_name[name].allocated_bytes
        or first_by_name[name].latest_metadata != second_by_name[name].latest_metadata
    )
    if changed:
        raise RuntimeError(f"refusing apply: scan metadata changed for {changed}")
    active = active_databases(args.container, args.mysql_user, offline_active)
    eligible = [item for item in second_scan if item.name not in active]
    if active:
        print(f"active_connection_count={len(active)}; active schemas are skipped")
    print("APPLY_PLAN (stable scan, rechecked PROCESSLIST):")
    print_candidates(eligible, active, cutoff)
    dropped: list[Schema] = []
    failures: list[str] = []
    for item in eligible:
        if not SCHEMA_RE.fullmatch(item.name):
            raise RuntimeError(f"refusing unexpected schema name: {item.name}")
        escaped = item.name.replace("`", "``")
        query = f"DROP DATABASE `{escaped}`;"
        env = os.environ.copy()
        if "MYSQL_PWD" not in env:
            raise RuntimeError("MYSQL_PWD disappeared before apply; refusing deletion")
        try:
            subprocess.run(
                ["docker", "exec", "-e", "MYSQL_PWD", "-i", args.container, "mysql", "--batch", "--user", args.mysql_user, "-e", query],
                check=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
        except subprocess.CalledProcessError as exc:
            failures.append(item.name)
            print(f"drop_failed={item.name} returncode={exc.returncode}", file=sys.stderr)
            continue
        dropped.append(item)
        print(f"dropped={item.name}")
    remaining = existing_databases(args.container, args.mysql_user)
    report = Path.cwd() / "mysql-cleanup-apply-after.tsv"
    report.write_text(
        "schema\\tallocated_bytes\\tstatus\\n"
        + "\\n".join(
            f"{item.name}\\t{item.allocated_bytes}\\tdropped" for item in dropped
        )
        + ("\\n" if dropped else "")
        + "remaining_wa_test_count\\t" + str(len(remaining)) + "\\tremaining\\n"   # legacy key, kept for existing parsers
        + "remaining_test_count\\t" + str(len(remaining)) + "\\tremaining\\n"
        + ("failed\\t" + ",".join(failures) + "\\tfailed\\n" if failures else ""),
        encoding="utf-8",
    )
    print(f"dropped_count={len(dropped)} dropped_allocated_bytes={sum(x.allocated_bytes for x in dropped)}")
    print(f"remaining_wa_test_count={len(remaining)}")   # legacy key, kept for existing parsers
    print(f"remaining_test_count={len(remaining)}")
    print(f"failed_count={len(failures)} apply_after={report}")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
