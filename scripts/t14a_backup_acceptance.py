"""Run T14-A real MySQL/private-file backup and isolated restore acceptance."""

import argparse
import json
import os
import shlex
import shutil
import time
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.modules.operations.backup import BackupError, backup, restore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--target-url", required=True)
    parser.add_argument("--private-dir", required=True, type=Path)
    parser.add_argument("--restore-dir", required=True, type=Path)
    parser.add_argument("--encrypted", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument(
        "--dump-command",
        default="docker exec -i infra-mysql-1 mysqldump",
    )
    parser.add_argument(
        "--mysql-command",
        default="docker exec -i infra-mysql-1 mysql",
    )
    args = parser.parse_args()
    passphrase = os.environ.get("BACKUP_PASSPHRASE", "")
    source = make_url(args.source_url)
    target = make_url(args.target_url)
    if not (source.database or "").endswith("_test") or not (
        target.database or ""
    ).endswith("_test"):
        raise SystemExit("source and target must be isolated _test schemas")
    server = create_engine(target.set(database="mysql"))
    with server.begin() as connection:
        connection.exec_driver_sql(
            f"DROP DATABASE IF EXISTS `{target.database}`"
        )
    server.dispose()
    shutil.rmtree(args.restore_dir, ignore_errors=True)
    args.encrypted.unlink(missing_ok=True)

    started = time.monotonic()
    manifest = backup(
        database_url=args.source_url,
        private_dir=args.private_dir,
        output=args.encrypted,
        passphrase=passphrase,
        dump_command=shlex.split(args.dump_command),
    )
    restored = restore(
        encrypted=args.encrypted,
        target_url=args.target_url,
        private_dir=args.restore_dir,
        passphrase=passphrase,
        mysql_command=shlex.split(args.mysql_command),
        workers_stopped=True,
    )
    elapsed = time.monotonic() - started

    engine = create_engine(args.target_url)
    with engine.connect() as connection:
        revision = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        states = dict(
            connection.execute(
                text(
                    "SELECT status,COUNT(*) FROM notification_deliveries "
                    "GROUP BY status"
                )
            ).all()
        )
        unknown_next_attempt = connection.execute(
            text(
                "SELECT COUNT(*) FROM notification_deliveries "
                "WHERE status='unknown' AND next_attempt_at IS NOT NULL"
            )
        ).scalar_one()
    engine.dispose()
    assert manifest == restored
    assert revision == manifest["migration_revision"]
    assert int(unknown_next_attempt) == 0

    corrupted = args.encrypted.with_suffix(".corrupted")
    corrupted.write_bytes(args.encrypted.read_bytes()[:-8])
    corrupt_database = (
        f"{target.database.removesuffix('_test')}_corrupt_test"
    )
    try:
        restore(
            encrypted=corrupted,
            target_url=str(target.set(database=corrupt_database)),
            private_dir=args.restore_dir.with_name(
                args.restore_dir.name + "-corrupt"
            ),
            passphrase=passphrase,
            mysql_command=shlex.split(args.mysql_command),
            workers_stopped=True,
        )
    except BackupError:
        corruption_rejected = True
    else:
        corruption_rejected = False
    finally:
        corrupted.unlink(missing_ok=True)
    assert corruption_rejected

    try:
        restore(
            encrypted=args.encrypted,
            target_url=args.target_url,
            private_dir=args.restore_dir.with_name(
                args.restore_dir.name + "-twice"
            ),
            passphrase=passphrase,
            mysql_command=shlex.split(args.mysql_command),
            workers_stopped=True,
        )
    except BackupError:
        existing_target_rejected = True
    else:
        existing_target_rejected = False
    assert existing_target_rejected

    evidence = {
        "source_database": source.database,
        "target_database": target.database,
        "migration_revision": revision,
        "table_counts": manifest["table_counts"],
        "notification_states": states,
        "unknown_next_attempt": int(unknown_next_attempt),
        "private_file_count": len(manifest["files"]),
        "encrypted_backup_bytes": args.encrypted.stat().st_size,
        "restore_seconds": round(elapsed, 3),
        "corruption_rejected": corruption_rejected,
        "existing_target_rejected": existing_target_rejected,
        "production_rpo_rto_claimed": False,
    }
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    main()
