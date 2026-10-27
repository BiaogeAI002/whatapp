"""Seed disposable F20.02-B1 expired Export File retention records."""

import argparse
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import db
from app.core.config import Settings
from app.modules.contact_imports.models import ContactImport
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity import security as sec
from app.modules.identity.models import (
    JobRun,
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)
from sqlalchemy.engine import make_url


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2002b1-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    tenant_code = f"f2002b1-{suffix}"
    username = "f2002b1-admin"
    password = "f2002b1-acceptance-123"
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    timestamp = _now()
    settings = Settings()
    storage_root = Path(settings.files_private_dir)
    storage_root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def create_file(
        label: str,
        *,
        purpose: str,
        expires_at: datetime | None,
        status: str = "ready",
    ) -> tuple[str, str, bytes]:
        file_id = str(uuid.uuid4())
        storage_key = f"acceptance/f2002b1/{file_id}.csv"
        content = f"name,phone,note\n{label},+8613800138000,f2002b1\n".encode()
        path = storage_root / storage_key
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(0o600)
        return file_id, storage_key, content

    def owner_job(
        session,
        file_id: str,
        *,
        status: str,
        export_id: str,
        expires_at: datetime,
    ) -> JobRun:
        run = JobRun(
            tenant_id=tenant_id,
            kind="export_generate",
            resource_type="export",
            resource_id=export_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=1,
            status=status,
            processed=1 if status == "succeeded" else 0,
            succeeded=1 if status == "succeeded" else 0,
            failed=0,
            attempt=1,
            created_at=timestamp - timedelta(hours=2),
            updated_at=timestamp - timedelta(hours=2),
            version=2,
        )
        session.add(run)
        session.flush()
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                id=export_id,
                job_id=run.id,
                dataset="contacts",
                requested_by=member_id,
                filters={},
                fields=["contact_id"],
                file_id=file_id,
                expires_at=expires_at,
                created_at=timestamp - timedelta(hours=2),
                updated_at=timestamp - timedelta(hours=2),
                version=2,
            )
        )
        return run

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F20.02-B1 retention acceptance",
            description="Synthetic local retention acceptance tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        user = User(
            id=user_id,
            email_normalized=f"{username}-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            disabled=False,
        )
        member = Membership(
            id=member_id,
            tenant_id=tenant_id,
            user_id=user_id,
            login_name=username,
            display_name="F20.02-B1 acceptance operator",
            status="active",
            authz_version=1,
        )
        role = Role(
            id=role_id,
            tenant_id=tenant_id,
            name=f"file-retention-{suffix}",
            enabled=True,
        )
        session.add_all([tenant, user])
        session.flush()
        session.add_all([member, role])
        session.flush()
        for permission in ("files.read", "files.write"):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role_id,
                    permission_code=permission,
                )
            )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=member_id,
                role_id=role_id,
            )
        )

        definitions = {
            "expired": create_file(
                "f2002b1-expired",
                purpose="export",
                expires_at=timestamp - timedelta(hours=1),
            ),
            "unexpired": create_file(
                "f2002b1-unexpired",
                purpose="export",
                expires_at=timestamp + timedelta(hours=1),
            ),
            "contact_import": create_file(
                "f2002b1-contact-import",
                purpose="contact_import",
                expires_at=timestamp - timedelta(hours=1),
            ),
            "unfinished_owner": create_file(
                "f2002b1-unfinished-owner",
                purpose="export",
                expires_at=timestamp - timedelta(hours=1),
            ),
        }
        for label, purpose, status, expires_at, content, storage_key in (
            (
                "f2002b1-expired",
                "export",
                "ready",
                timestamp - timedelta(hours=1),
                definitions["expired"][2],
                definitions["expired"][1],
            ),
            (
                "f2002b1-unexpired",
                "export",
                "ready",
                timestamp + timedelta(hours=1),
                definitions["unexpired"][2],
                definitions["unexpired"][1],
            ),
            (
                "f2002b1-contact-import",
                "contact_import",
                "ready",
                timestamp - timedelta(hours=1),
                definitions["contact_import"][2],
                definitions["contact_import"][1],
            ),
            (
                "f2002b1-unfinished-owner",
                "export",
                "ready",
                timestamp - timedelta(hours=1),
                definitions["unfinished_owner"][2],
                definitions["unfinished_owner"][1],
            ),
        ):
            key = (
                "contact_import"
                if label.endswith("contact-import")
                else label.removeprefix("f2002b1-").replace("-", "_")
            )
            file_id, storage_key, _content = definitions[key]
            session.add(
                FileRecord(
                    tenant_id=tenant_id,
                    id=file_id,
                    purpose=purpose,
                    storage_key=storage_key,
                    filename=f"{label}.csv",
                    declared_mime="text/csv",
                    detected_mime="text/csv",
                    size_bytes=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    status=status,
                    upload_token_hash=None,
                    upload_expires_at=(
                        timestamp + timedelta(minutes=15)
                        if purpose == "contact_import"
                        else None
                    ),
                    uploaded_at=timestamp,
                    expires_at=expires_at,
                    scan_engine="acceptance",
                    scan_checked_at=timestamp,
                    error_code=None,
                    created_by=member_id,
                    created_at=timestamp,
                    updated_at=timestamp,
                    version=1,
                )
            )

        session.flush()
        expired_id = definitions["expired"][0]
        unexpired_id = definitions["unexpired"][0]
        contact_id = definitions["contact_import"][0]
        unfinished_id = definitions["unfinished_owner"][0]
        owner_job(
            session,
            expired_id,
            status="succeeded",
            export_id=str(uuid.uuid4()),
            expires_at=timestamp - timedelta(hours=1),
        )
        owner_job(
            session,
            unexpired_id,
            status="succeeded",
            export_id=str(uuid.uuid4()),
            expires_at=timestamp + timedelta(hours=1),
        )
        owner_job(
            session,
            unfinished_id,
            status="pending",
            export_id=str(uuid.uuid4()),
            expires_at=timestamp - timedelta(hours=1),
        )
        session.add(
            ContactImport(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                source_kind="csv",
                file_id=contact_id,
                mapping={"phone": "phone"},
                source_hash=hashlib.sha256(definitions["contact_import"][2]).hexdigest(),
                config_hash=hashlib.sha256(b"f2002b1").hexdigest(),
                default_region="CN",
                status="ready",
                counts={
                    "total": 1,
                    "valid": 1,
                    "error": 0,
                    "duplicate": 0,
                    "conflict": 0,
                },
                validation_job_id=None,
                processing_job_id=None,
                initiator_member_id=member_id,
                confirmed_by=None,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()

    seed = {
        "tenant_code": tenant_code,
        "tenant_id": tenant_id,
        "username": username,
        "password": password,
        "member_id": member_id,
        "expired_file_id": expired_id,
        "expired_storage_key": definitions["expired"][1],
        "unexpired_file_id": unexpired_id,
        "unexpired_storage_key": definitions["unexpired"][1],
        "contact_import_file_id": contact_id,
        "contact_import_storage_key": definitions["contact_import"][1],
        "unfinished_file_id": unfinished_id,
        "unfinished_storage_key": definitions["unfinished_owner"][1],
    }
    Path(args.output).write_text(
        json.dumps(seed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "username": username,
                "expired_file_id": expired_id,
            }
        )
    )


if __name__ == "__main__":
    main()
