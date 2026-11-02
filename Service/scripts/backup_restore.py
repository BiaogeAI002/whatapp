"""CLI for T14-A encrypted MySQL/private-file backup and isolated restore."""

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from app.modules.operations.backup import backup, restore


def _command(value: str, default: str) -> list[str]:
    command = shlex.split(value or default)
    if not command:
        raise SystemExit("backup command cannot be empty")
    return command


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)

    create = subparsers.add_parser("backup")
    create.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    create.add_argument("--private-dir", required=True, type=Path)
    create.add_argument("--output", required=True, type=Path)
    create.add_argument(
        "--dump-command",
        default=os.environ.get("BACKUP_DUMP_COMMAND", "mysqldump"),
    )
    create.add_argument("--source-writes-stopped", action="store_true")

    recover = subparsers.add_parser("restore")
    recover.add_argument("--encrypted", required=True, type=Path)
    recover.add_argument("--target-url", required=True)
    recover.add_argument("--private-dir", required=True, type=Path)
    recover.add_argument(
        "--mysql-command",
        default=os.environ.get("BACKUP_MYSQL_COMMAND", "mysql"),
    )
    recover.add_argument("--workers-stopped", action="store_true")

    args = parser.parse_args()
    passphrase = os.environ.get("BACKUP_PASSPHRASE", "")
    try:
        if args.action == "backup":
            if not args.database_url:
                raise SystemExit("DATABASE_URL or --database-url is required")
            result = backup(
                database_url=args.database_url,
                private_dir=args.private_dir,
                output=args.output,
                passphrase=passphrase,
                dump_command=_command(args.dump_command, "mysqldump"),
                source_writes_stopped=args.source_writes_stopped,
            )
        else:
            result = restore(
                encrypted=args.encrypted,
                target_url=args.target_url,
                private_dir=args.private_dir,
                passphrase=passphrase,
                mysql_command=_command(args.mysql_command, "mysql"),
                workers_stopped=args.workers_stopped,
            )
    except ValueError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"status": "ok", "manifest": result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
