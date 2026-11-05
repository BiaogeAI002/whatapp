"""Seed disposable F20.02 file-usage acceptance tenants."""

import argparse
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import db
from app.core.config import Settings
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


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _member(
    tenant: Tenant,
    *,
    login_name: str,
    password: str,
    suffix: str,
) -> tuple[User, Membership]:
    user = User(
        id=str(uuid.uuid4()),
        email_normalized=f"{login_name}-{suffix}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        disabled=False,
    )
    membership = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant.id,
        user_id=user.id,
        login_name=login_name,
        display_name=login_name,
        status="active",
        authz_version=1,
    )
    return user, membership


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2002-usage-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    timestamp = _now()
    password = "f2002-usage-acceptance-123"

    tenant_a = Tenant(
        id=str(uuid.uuid4()),
        code=f"f2002-usage-a-{suffix}",
        name="F20.02 usage acceptance A",
        description="Synthetic tenant storage usage acceptance",
        status="active",
        timezone="Pacific/Honolulu",
    )
    tenant_b = Tenant(
        id=str(uuid.uuid4()),
        code=f"f2002-usage-b-{suffix}",
        name="F20.02 usage acceptance B",
        description="Synthetic cross-tenant storage usage acceptance",
        status="active",
        timezone="Pacific/Honolulu",
    )
    admin_user, admin = _member(
        tenant_a,
        login_name="f2002-usage-admin",
        password=password,
        suffix=suffix,
    )
    other_user, other_member = _member(
        tenant_b,
        login_name="f2002-usage-other",
        password=password,
        suffix=suffix,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_a.id,
        name=f"file-usage-acceptance-{suffix}",
        enabled=True,
    )

    def file_row(
        *,
        tenant_id: str,
        member_id: str,
        filename: str,
        status: str,
        size_bytes: int,
    ) -> FileRecord:
        file_id = str(uuid.uuid4())
        pending = status == "pending_upload"
        return FileRecord(
            tenant_id=tenant_id,
            id=file_id,
            purpose="contact_import",
            storage_key=(
                f"acceptance/f2002-usage/{tenant_id}/{file_id}.csv"
            ),
            filename=filename,
            declared_mime="text/csv",
            detected_mime=None if pending else "text/csv",
            size_bytes=size_bytes,
            sha256=None if pending else hashlib.sha256(file_id.encode()).hexdigest(),
            status=status,
            upload_token_hash="a" * 64 if pending else None,
            upload_expires_at=timestamp + timedelta(minutes=15),
            uploaded_at=None if pending else timestamp,
            expires_at=None,
            scan_engine=None if pending else "acceptance",
            scan_checked_at=(
                timestamp if status in {"ready", "rejected"} else None
            ),
            error_code="FILE_INFECTED" if status == "rejected" else None,
            created_by=member_id,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )

    rows = [
        file_row(
            tenant_id=tenant_a.id,
            member_id=admin.id,
            filename=f"f2002-usage-ready-{index:02d}.csv",
            status="ready",
            size_bytes=10,
        )
        for index in range(23)
    ]
    rows.extend(
        [
            file_row(
                tenant_id=tenant_a.id,
                member_id=admin.id,
                filename="f2002-usage-scanning.csv",
                status="scanning",
                size_bytes=40,
            ),
            file_row(
                tenant_id=tenant_a.id,
                member_id=admin.id,
                filename="f2002-usage-rejected.csv",
                status="rejected",
                size_bytes=20,
            ),
            file_row(
                tenant_id=tenant_a.id,
                member_id=admin.id,
                filename="f2002-usage-deleted.csv",
                status="deleted",
                size_bytes=90,
            ),
            file_row(
                tenant_id=tenant_a.id,
                member_id=admin.id,
                filename="f2002-usage-pending.csv",
                status="pending_upload",
                size_bytes=999,
            ),
            file_row(
                tenant_id=tenant_b.id,
                member_id=other_member.id,
                filename="f2002-usage-other.csv",
                status="ready",
                size_bytes=500,
            ),
        ]
    )

    with db.session() as session:
        session.add_all([tenant_a, tenant_b])
        session.flush()
        session.add_all([admin_user, other_user])
        session.flush()
        session.add_all([admin, other_member, role])
        session.flush()
        for permission in (
            "files.read",
            "files.write",
            "contacts.import",
            "contacts.pii.read",
        ):
            session.add(
                RolePermission(
                    tenant_id=tenant_a.id,
                    role_id=role.id,
                    permission_code=permission,
                )
            )
        session.add(
            MemberRole(
                tenant_id=tenant_a.id,
                membership_id=admin.id,
                role_id=role.id,
            )
        )
        session.add_all(rows)
        session.commit()

    seed = {
        "tenant_code": tenant_a.code,
        "username": admin.login_name,
        "password": password,
        "tenant_a_id": tenant_a.id,
        "tenant_b_id": tenant_b.id,
        "expected": {
            "stored_file_count": 25,
            "stored_bytes": 290,
            "ready_file_count": 23,
            "ready_bytes": 230,
            "processing_file_count": 1,
            "processing_bytes": 40,
        },
        "tenant_b_expected": {
            "stored_file_count": 1,
            "stored_bytes": 500,
            "ready_file_count": 1,
            "ready_bytes": 500,
            "processing_file_count": 0,
            "processing_bytes": 0,
        },
        "visible_total_rows": 27,
        "first_page_rows": 20,
    }
    Path(args.output).write_text(
        json.dumps(seed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(seed, ensure_ascii=False))


if __name__ == "__main__":
    main()
