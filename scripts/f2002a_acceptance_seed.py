"""Seed disposable F20.02-A files, references and deletion permissions."""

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


def _file_content(name: str) -> bytes:
    return f"name,phone,note\n{name},+8613800138000,f2002a\n".encode()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2002a-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    tenant_code = f"f2002a-{suffix}"
    username = "f2002a-admin"
    password = "f2002a-acceptance-123"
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
        purpose: str = "contact_import",
        status: str = "ready",
    ) -> tuple[str, str, bytes]:
        file_id = str(uuid.uuid4())
        storage_key = f"acceptance/f2002a/{file_id}.csv"
        content = _file_content(label)
        path = storage_root / storage_key
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(0o600)
        return file_id, storage_key, content

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F20.02-A safe delete acceptance",
            description="Synthetic local acceptance tenant",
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
            display_name="F20.02-A acceptance operator",
            status="active",
            authz_version=1,
        )
        role = Role(
            id=role_id,
            tenant_id=tenant_id,
            name=f"file-delete-acceptance-{suffix}",
            enabled=True,
        )
        session.add_all([tenant, user])
        session.flush()
        session.add_all([member, role])
        session.flush()
        for permission in (
            "files.read",
            "files.write",
            "contacts.read",
            "contacts.import",
        ):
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

        ui_file_id, ui_storage_key, _ = create_file("f2002a-ui-delete")
        api_file_id, api_storage_key, _ = create_file("f2002a-api-replay")
        import_file_id, import_storage_key, _ = create_file(
            "f2002a-import-referenced"
        )
        scanning_file_id, scanning_storage_key, _ = create_file(
            "f2002a-scanning",
            status="scanning",
        )
        export_file_id, export_storage_key, _ = create_file(
            "f2002a-export-referenced",
            purpose="export",
        )

        files = [
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose=purpose,
                storage_key=storage_key,
                filename=filename,
                declared_mime="text/csv",
                detected_mime="text/csv",
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                status=file_status,
                upload_token_hash=None,
                upload_expires_at=(
                    timestamp + timedelta(minutes=15)
                    if purpose == "contact_import"
                    else None
                ),
                uploaded_at=timestamp,
                expires_at=timestamp + timedelta(hours=24),
                scan_engine="acceptance",
                scan_checked_at=(
                    timestamp if file_status == "ready" else None
                ),
                error_code=None,
                created_by=member_id,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
            for (
                file_id,
                purpose,
                storage_key,
                filename,
                file_status,
                content,
            ) in (
                (
                    ui_file_id,
                    "contact_import",
                    ui_storage_key,
                    "f2002a-ui-delete.csv",
                    "ready",
                    _file_content("f2002a-ui-delete"),
                ),
                (
                    api_file_id,
                    "contact_import",
                    api_storage_key,
                    "f2002a-api-replay.csv",
                    "ready",
                    _file_content("f2002a-api-replay"),
                ),
                (
                    import_file_id,
                    "contact_import",
                    import_storage_key,
                    "f2002a-import-referenced.csv",
                    "ready",
                    _file_content("f2002a-import-referenced"),
                ),
                (
                    scanning_file_id,
                    "contact_import",
                    scanning_storage_key,
                    "f2002a-scanning.csv",
                    "scanning",
                    _file_content("f2002a-scanning"),
                ),
                (
                    export_file_id,
                    "export",
                    export_storage_key,
                    "f2002a-export-referenced.csv",
                    "ready",
                    _file_content("f2002a-export-referenced"),
                ),
            )
        ]
        session.add_all(files)
        session.flush()

        import_reference_id = str(uuid.uuid4())
        session.add(
            ContactImport(
                tenant_id=tenant_id,
                id=import_reference_id,
                source_kind="csv",
                file_id=import_file_id,
                mapping={"phone": "phone"},
                source_hash=hashlib.sha256(
                    _file_content("f2002a-import-referenced")
                ).hexdigest(),
                config_hash=hashlib.sha256(b"f2002a-config").hexdigest(),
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
        export_reference_id = str(uuid.uuid4())
        export_job = JobRun(
            tenant_id=tenant_id,
            kind="export_generate",
            resource_type="export",
            resource_id=export_reference_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=1,
            status="succeeded",
            processed=1,
            succeeded=1,
            failed=0,
            attempt=1,
            created_at=timestamp,
            updated_at=timestamp,
            version=2,
        )
        session.add(export_job)
        session.flush()
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                id=export_reference_id,
                job_id=export_job.id,
                dataset="contacts",
                requested_by=member_id,
                filters={},
                fields=["contact_id"],
                file_id=export_file_id,
                expires_at=timestamp + timedelta(hours=24),
                created_at=timestamp,
                updated_at=timestamp,
                version=2,
            )
        )
        session.commit()

    seed = {
        "tenant_code": tenant_code,
        "tenant_id": tenant_id,
        "username": username,
        "member_id": member_id,
        "password": password,
        "ui_file_id": ui_file_id,
        "api_file_id": api_file_id,
        "import_file_id": import_file_id,
        "scanning_file_id": scanning_file_id,
        "export_file_id": export_file_id,
        "ui_storage_key": ui_storage_key,
        "api_storage_key": api_storage_key,
        "import_storage_key": import_storage_key,
        "scanning_storage_key": scanning_storage_key,
        "export_storage_key": export_storage_key,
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
                "ui_file_id": ui_file_id,
                "api_file_id": api_file_id,
            }
        )
    )


if __name__ == "__main__":
    main()
