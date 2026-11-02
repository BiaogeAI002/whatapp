"""Seed disposable DEC16/F20.02-B2A private File download records."""

import argparse
import base64
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import db
from app.core.config import Settings
from app.modules.contact_imports.models import ContactImport
from app.modules.files.models import FileRecord
from app.modules.identity import security as sec
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)
from sqlalchemy.engine import make_url

CSV = b"Phone,Name\n13800138000,Private Acceptance\n"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2002b2a-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    tenant_code = f"f2002b2a-{suffix}"
    password = "f2002b2a-acceptance-123"
    tenant_id = str(uuid.uuid4())
    admin_user_id = str(uuid.uuid4())
    admin_member_id = str(uuid.uuid4())
    admin_role_id = str(uuid.uuid4())
    reader_user_id = str(uuid.uuid4())
    reader_member_id = str(uuid.uuid4())
    reader_role_id = str(uuid.uuid4())
    file_id = str(uuid.uuid4())
    import_id = str(uuid.uuid4())
    timestamp = _now()
    settings = Settings()
    storage_root = Path(settings.files_private_dir)
    storage_key = f"acceptance/f2002b2a/{file_id}.csv"
    path = storage_root / storage_key
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(CSV)
    path.chmod(0o600)

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F20.02-B2A private download acceptance",
            description="Synthetic local private download tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        admin_user = User(
            id=admin_user_id,
            email_normalized=f"f2002b2a-admin-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            disabled=False,
        )
        reader_user = User(
            id=reader_user_id,
            email_normalized=f"f2002b2a-reader-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            disabled=False,
        )
        admin = Membership(
            id=admin_member_id,
            tenant_id=tenant_id,
            user_id=admin_user_id,
            login_name="f2002b2a-admin",
            display_name="F20.02-B2A admin",
            status="active",
            authz_version=1,
        )
        reader = Membership(
            id=reader_member_id,
            tenant_id=tenant_id,
            user_id=reader_user_id,
            login_name="f2002b2a-reader",
            display_name="F20.02-B2A reader",
            status="active",
            authz_version=1,
        )
        admin_role = Role(
            id=admin_role_id,
            tenant_id=tenant_id,
            name=f"private-download-admin-{suffix}",
            enabled=True,
        )
        reader_role = Role(
            id=reader_role_id,
            tenant_id=tenant_id,
            name=f"private-download-reader-{suffix}",
            enabled=True,
        )
        session.add_all([tenant, admin_user, reader_user])
        session.flush()
        session.add_all([admin, reader, admin_role, reader_role])
        session.flush()
        for permission in (
            "files.read",
            "files.write",
            "contacts.import",
            "contacts.pii.read",
            "contacts.read",
        ):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=admin_role_id,
                    permission_code=permission,
                )
            )
        for permission in ("files.read", "contacts.import"):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=reader_role_id,
                    permission_code=permission,
                )
            )
        session.add_all(
            [
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=admin_member_id,
                    role_id=admin_role_id,
                ),
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=reader_member_id,
                    role_id=reader_role_id,
                ),
            ]
        )
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose="contact_import",
                storage_key=storage_key,
                filename="private-download-source.csv",
                declared_mime="text/csv",
                detected_mime="text/csv",
                size_bytes=len(CSV),
                sha256=hashlib.sha256(CSV).hexdigest(),
                status="ready",
                upload_token_hash=None,
                upload_expires_at=timestamp - timedelta(minutes=1),
                uploaded_at=timestamp,
                expires_at=None,
                scan_engine="acceptance",
                scan_checked_at=timestamp,
                error_code=None,
                created_by=admin_member_id,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.flush()
        session.add(
            ContactImport(
                tenant_id=tenant_id,
                id=import_id,
                source_kind="csv",
                file_id=file_id,
                mapping={"phone": "Phone"},
                source_hash=hashlib.sha256(CSV).hexdigest(),
                config_hash=hashlib.sha256(b"f2002b2a").hexdigest(),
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
                initiator_member_id=admin_member_id,
                confirmed_by=None,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()

    seed = {
        "tenant_code": tenant_code,
        "password": password,
        "tenant_id": tenant_id,
        "admin_username": "f2002b2a-admin",
        "admin_member_id": admin_member_id,
        "reader_username": "f2002b2a-reader",
        "reader_member_id": reader_member_id,
        "file_id": file_id,
        "import_id": import_id,
        "storage_key": storage_key,
        "csv_base64": base64.b64encode(CSV).decode(),
    }
    Path(args.output).write_text(
        json.dumps(seed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "admin_username": seed["admin_username"],
                "file_id": file_id,
            }
        )
    )


if __name__ == "__main__":
    main()
