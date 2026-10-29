"""Seed F21.02-F-A local Job recovery browser evidence."""

import argparse
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyotp
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    JobRun,
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2102fa-seed.json")
    args = parser.parse_args()

    settings = Settings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(settings.database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    keyring = SecretKeyring.from_settings(settings)
    tenant_id = str(uuid.uuid4())
    tenant_code = f"acme-f2102fa-{uuid.uuid4().hex[:6]}"
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    username = "f2102fa-operator"
    password = "f2102fa-acceptance-123"
    secret = pyotp.random_base32()
    current = _now()

    definitions = (
        ("file_scan", "file"),
        ("contact_import_validate", "contact_import"),
        ("contact_import_apply", "contact_import"),
        ("export_generate", "export"),
        ("keyword_scan", "keyword_scan"),
    )
    jobs = []
    for index, (kind, resource_type) in enumerate(definitions):
        resource_id = str(uuid.uuid4())
        jobs.append(
            {
                "id": str(uuid.uuid4()),
                "kind": kind,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "created_at": current - timedelta(seconds=index),
            }
        )

    with db.session() as session:
        session.add(
            Tenant(
                id=tenant_id,
                code=tenant_code,
                name="F21.02-F-A local Job recovery evidence",
                description="Synthetic local recovery evidence",
                status="active",
                timezone="Pacific/Honolulu",
            )
        )
        session.flush()
        session.add(
            User(
                id=user_id,
                email_normalized=(
                    f"f2102fa-{uuid.uuid4().hex[:8]}@acceptance.invalid"
                ),
                password_hash=sec.hash_password(password),
                mfa_secret_ref=keyring.encrypt(
                    secret,
                    context=f"user-mfa:{user_id}",
                ),
                disabled=False,
            )
        )
        session.flush()
        session.add_all(
            [
                Membership(
                    id=member_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    login_name=username,
                    display_name=username,
                    status="active",
                    authz_version=1,
                ),
                Role(
                    id=role_id,
                    tenant_id=tenant_id,
                    name=f"f2102fa-{uuid.uuid4().hex[:8]}",
                    enabled=True,
                ),
            ]
        )
        session.flush()
        session.add(
            RolePermission(
                tenant_id=tenant_id,
                role_id=role_id,
                permission_code="jobs.read",
            )
        )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=member_id,
                role_id=role_id,
            )
        )
        for item in jobs:
            session.add(
                JobRun(
                    id=item["id"],
                    tenant_id=tenant_id,
                    kind=item["kind"],
                    resource_type=item["resource_type"],
                    resource_id=item["resource_id"],
                    initiator_type="member",
                    initiator_id=member_id,
                    expected_resource_version=1,
                    result_resource_type=item["resource_type"],
                    result_resource_id=item["resource_id"],
                    processed=1,
                    succeeded=1,
                    failed=0,
                    status="succeeded",
                    attempt=1,
                    lease_until=None,
                    lease_generation=2,
                    next_retry_at=None,
                    error_code=None,
                    created_at=item["created_at"],
                    updated_at=item["created_at"],
                    version=3,
                )
            )
        session.commit()

    evidence = {
        "tenant_id": tenant_id,
        "tenant_code": tenant_code,
        "username": username,
        "password": password,
        "totp_secret": secret,
        "member_id": member_id,
        "jobs": [
            {
                **item,
                "created_at": item["created_at"].isoformat(),
            }
            for item in jobs
        ],
    }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "job_kinds": [item["kind"] for item in jobs],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
