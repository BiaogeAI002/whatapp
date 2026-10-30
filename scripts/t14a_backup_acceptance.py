"""Run T14-A real MySQL/private-file backup and isolated restore acceptance."""

import argparse
import json
import os
import shlex
import shutil
import time
from pathlib import Path

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.modules.conversations.models import Conversation, Message
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun, Tenant
from app.modules.notifications.models import NotificationDelivery
from app.modules.operations.backup import (
    BackupError,
    backup,
    restore,
    sha256_file,
)


def _verify_seeded_restore(
    engine,
    evidence: dict,
    restore_dir: Path,
) -> dict[str, int]:
    tenant_ids = [tenant["id"] for tenant in evidence["tenants"]]
    primary_tenant_id = tenant_ids[0]
    with Session(engine) as session:
        restored_tenants = set(
            session.execute(
                select(Tenant.id).where(Tenant.id.in_(tenant_ids))
            ).scalars()
        )
        assert restored_tenants == set(tenant_ids)

        restored_messages = 0
        for item in evidence["conversations"]:
            conversation = session.get(
                Conversation,
                (item["tenant_id"], item["id"]),
            )
            message = session.get(
                Message,
                (item["tenant_id"], item["message_id"]),
            )
            assert conversation is not None
            assert message is not None and message.conversation_id == conversation.id
            restored_messages += 1

        file_evidence = evidence["private_file"]
        file_row = session.get(
            FileRecord,
            (primary_tenant_id, file_evidence["id"]),
        )
        assert file_row is not None
        assert file_row.storage_key == file_evidence["storage_key"]
        assert file_row.size_bytes == file_evidence["size"]
        assert file_row.sha256 == file_evidence["sha256"]
        assert not restore_dir.is_symlink()
        restored_file = restore_dir / file_row.storage_key
        resolved_root = restore_dir.resolve()
        restored_file.resolve().relative_to(resolved_root)
        assert restored_file.is_file() and not restored_file.is_symlink()
        assert restored_file.stat().st_size == file_evidence["size"]
        assert sha256_file(restored_file) == file_evidence["sha256"]

        job = session.get(JobRun, (primary_tenant_id, evidence["job"]["id"]))
        assert job is not None and job.status == evidence["job"]["status"] == "pending"

        for status, item in evidence["notifications"].items():
            delivery = session.get(
                NotificationDelivery,
                (primary_tenant_id, item["id"]),
            )
            assert delivery is not None
            assert delivery.status == item["status"] == status

    return {
        "tenants": len(restored_tenants),
        "conversations": len(evidence["conversations"]),
        "messages": restored_messages,
        "files": 1,
        "jobs": 1,
        "notifications": len(evidence["notifications"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--target-url", required=True)
    parser.add_argument("--private-dir", required=True, type=Path)
    parser.add_argument("--restore-dir", required=True, type=Path)
    parser.add_argument("--encrypted", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--seed-evidence", required=True, type=Path)
    parser.add_argument("--source-writes-stopped", action="store_true")
    parser.add_argument(
        "--dump-command",
        default="docker exec -e MYSQL_PWD -i infra-mysql-1 mysqldump",
    )
    parser.add_argument(
        "--mysql-command",
        default="docker exec -e MYSQL_PWD -i infra-mysql-1 mysql",
    )
    args = parser.parse_args()
    passphrase = os.environ.get("BACKUP_PASSPHRASE", "")
    seed_evidence = json.loads(args.seed_evidence.read_text(encoding="utf-8"))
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
        source_writes_stopped=args.source_writes_stopped,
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
    assert manifest == restored
    assert revision == manifest["migration_revision"]
    assert int(unknown_next_attempt) == 0
    assert int(manifest["table_counts"].get("tenants", 0)) >= 2
    assert int(manifest["table_counts"].get("messages", 0)) >= 1
    assert int(manifest["table_counts"].get("files", 0)) >= 1
    assert int(manifest["table_counts"].get("job_runs", 0)) >= 1
    seeded_checks = _verify_seeded_restore(
        engine,
        seed_evidence,
        args.restore_dir,
    )
    engine.dispose()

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
        "source_writes_stopped_self_attested": args.source_writes_stopped,
        "seeded_restore": seeded_checks,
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
