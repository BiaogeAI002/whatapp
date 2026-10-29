"""Seed disposable F21.02-D local in-flight Job cancellation acceptance data."""

import argparse
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyotp
from app import db
from app.core.config import Settings
from app.modules.files.models import FileRecord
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
from sqlalchemy.engine import make_url


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _actor(
    keyring: SecretKeyring,
    *,
    tenant_id: str,
    login_name: str,
    password: str,
    codes: tuple[str, ...],
) -> dict:
    user_id = str(uuid.uuid4())
    secret = (
        pyotp.random_base32()
        if set(codes) & sec.ADMIN_PERMISSIONS
        else None
    )
    user = User(
        id=user_id,
        email_normalized=f"{login_name}-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=(
            keyring.encrypt(secret, context=f"user-mfa:{user_id}")
            if secret is not None
            else None
        ),
        disabled=False,
    )
    member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user_id,
        login_name=login_name,
        display_name=login_name,
        status="active",
        authz_version=1,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name=f"{login_name}-{uuid.uuid4().hex[:8]}",
        enabled=True,
    )
    return {
        "user": user,
        "member": member,
        "role": role,
        "codes": codes,
        "secret": secret,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2102d-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    password = "f2102d-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2102d"
    other_tenant_code = "acme-f2102d-other"
    current = _now()

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F21.02-D local cancellation acceptance",
                    description="Synthetic local in-flight cancellation acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F21.02-D cancellation isolation tenant",
                    description="Synthetic cross-tenant cancellation isolation",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()

        operator = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2102d-operator",
            password=password,
            codes=(
                "jobs.read",
                "jobs.cancel",
                "files.read",
                "files.write",
            ),
        )
        reader = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2102d-reader",
            password=password,
            codes=("jobs.read",),
        )
        other_operator = _actor(
            keyring,
            tenant_id=other_tenant_id,
            login_name="f2102d-other",
            password=password,
            codes=("jobs.read", "jobs.cancel"),
        )
        actors = (operator, reader, other_operator)
        session.add_all([actor["user"] for actor in actors])
        session.flush()
        session.add_all(
            [actor["member"] for actor in actors]
            + [actor["role"] for actor in actors]
        )
        session.flush()

        for actor in actors:
            role = actor["role"]
            member = actor["member"]
            session.add_all(
                [
                    RolePermission(
                        tenant_id=role.tenant_id,
                        role_id=role.id,
                        permission_code=code,
                    )
                    for code in actor["codes"]
                ]
            )
            session.add(
                MemberRole(
                    tenant_id=role.tenant_id,
                    membership_id=member.id,
                    role_id=role.id,
                )
            )

        content = b"name,phone\nAlice,+8613800138000\n"
        file_id = str(uuid.uuid4())
        storage_key = f"tenants/{tenant_id}/quarantine/{file_id}"
        private_path = Path(settings.files_private_dir) / storage_key
        private_path.parent.mkdir(parents=True, exist_ok=True)
        private_path.write_bytes(content)
        file_row = FileRecord(
            tenant_id=tenant_id,
            id=file_id,
            purpose="contact_import",
            storage_key=storage_key,
            filename="f2102d-cancel.csv",
            declared_mime="text/csv",
            detected_mime="text/csv",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            status="scanning",
            upload_token_hash=None,
            upload_expires_at=current + timedelta(days=1),
            uploaded_at=current,
            expires_at=None,
            scan_engine=None,
            scan_checked_at=None,
            error_code=None,
            created_by=operator["member"].id,
        )
        session.add(file_row)
        session.flush()

        job_id = str(uuid.uuid4())
        session.add(
            JobRun(
                tenant_id=tenant_id,
                id=job_id,
                kind="file_scan",
                resource_type="file",
                resource_id=file_id,
                initiator_type="member",
                initiator_id=operator["member"].id,
                expected_resource_version=file_row.version,
                processed=0,
                succeeded=0,
                failed=0,
                status="running",
                attempt=1,
                lease_until=current + timedelta(minutes=10),
                lease_generation=1,
                version=1,
                created_at=current,
                updated_at=current,
            )
        )
        external_job_id = str(uuid.uuid4())
        session.add(
            JobRun(
                tenant_id=tenant_id,
                id=external_job_id,
                kind="connection_revoke",
                resource_type="connection",
                resource_id=str(uuid.uuid4()),
                initiator_type="member",
                initiator_id=operator["member"].id,
                expected_resource_version=1,
                processed=0,
                succeeded=0,
                failed=0,
                status="running",
                attempt=1,
                lease_until=current + timedelta(minutes=10),
                lease_generation=1,
                version=1,
                created_at=current + timedelta(seconds=1),
                updated_at=current,
            )
        )
        session.commit()

        evidence = {
            "tenant_id": tenant_id,
            "tenant_code": tenant_code,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "operator_username": operator["member"].login_name,
            "operator_totp_secret": operator["secret"],
            "reader_username": reader["member"].login_name,
            "reader_totp_secret": reader["secret"],
            "other_username": other_operator["member"].login_name,
            "other_totp_secret": other_operator["secret"],
            "file_id": file_id,
            "file_storage_key": storage_key,
            "job_id": job_id,
            "job_generation": 1,
            "external_job_id": external_job_id,
        }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "file_id": file_id,
                "job_id": job_id,
                "external_job_id": external_job_id,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
