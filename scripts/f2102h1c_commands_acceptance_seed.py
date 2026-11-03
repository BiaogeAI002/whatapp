"""Seed isolated platform Job command acceptance data."""

import argparse
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyotp
from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    JobRun,
    Membership,
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    Tenant,
    TenantDomain,
    User,
)
from app.modules.platform_jobs.models import PlatformJobRun
from sqlalchemy.engine import make_url

PASSWORD = "f2102h1c-acceptance-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _platform_job(
    *,
    domain: TenantDomain,
    initiator_id: str,
    status: str,
    error_code: str | None,
    current: datetime,
    processed: int | None = None,
    succeeded: int | None = None,
    failed: int | None = None,
) -> PlatformJobRun:
    # 计数默认值必须沿用 Job 状态的既有种子语义；只有取消计数验收显式覆盖
    # pending 行，避免其余 fixture 被“全零默认”悄悄改成另一种业务事实。
    processed = (
        processed
        if processed is not None
        else 1 if status in {"failed", "succeeded"} else 0
    )
    succeeded = succeeded if succeeded is not None else 1 if status == "succeeded" else 0
    failed = failed if failed is not None else 1 if status == "failed" else 0
    return PlatformJobRun(
        id=str(uuid.uuid4()),
        kind="domain_verification",
        resource_type="domain",
        resource_id=domain.id,
        initiator_type="platform_member",
        initiator_id=initiator_id,
        expected_resource_version=domain.version,
        processed=processed,
        succeeded=succeeded,
        failed=failed,
        status=status,
        attempt=1 if status != "pending" else 0,
        lease_until=None,
        lease_generation=1 if status != "pending" else 0,
        next_retry_at=None,
        error_code="JOB_CANCELLED" if status == "cancelled" else error_code,
        created_at=current,
        updated_at=current,
        version=1,
    )


def seed() -> dict[str, Any]:
    settings = Settings()
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    current = _now()
    suffix = uuid.uuid4().hex[:8]
    keyring = SecretKeyring.from_settings(settings)
    platform_user_id = str(uuid.uuid4())
    platform_membership_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    tenant_id = str(uuid.uuid4())
    tenant_user_id = str(uuid.uuid4())
    tenant_membership_id = str(uuid.uuid4())
    domain_a = TenantDomain(
        tenant_id=tenant_id,
        id=str(uuid.uuid4()),
        host=f"h1c-a-{suffix}.acceptance.invalid",
        verification_hash=sec.token_hash(f"token-a-{suffix}"),
        verified_at=None,
        enabled=False,
        version=1,
        created_at=current,
        updated_at=current,
    )
    domain_b = TenantDomain(
        tenant_id=tenant_id,
        id=str(uuid.uuid4()),
        host=f"h1c-b-{suffix}.acceptance.invalid",
        verification_hash=sec.token_hash(f"token-b-{suffix}"),
        verified_at=None,
        enabled=False,
        version=1,
        created_at=current,
        updated_at=current,
    )
    pending = _platform_job(
        domain=domain_a,
        initiator_id=platform_membership_id,
        status="pending",
        error_code=None,
        current=current,
        # 仅用于取消语义验收：人为注入非零计数，验证 cancel 不伪造或清零；
        # 真实 pending Job 通常从 0/0/0 开始。
        processed=3,
        succeeded=1,
        failed=2,
    )
    failed = _platform_job(
        domain=domain_a,
        initiator_id=platform_membership_id,
        status="failed",
        error_code="DNS_RETRY_EXHAUSTED",
        current=current.replace(microsecond=0) - timedelta(seconds=1),
    )
    unknown = _platform_job(
        domain=domain_a,
        initiator_id=platform_membership_id,
        status="failed",
        error_code="EXTERNAL_RESULT_UNKNOWN",
        current=current.replace(microsecond=0) - timedelta(seconds=2),
    )
    shared_tenant_job = JobRun(
        id=pending.id,
        tenant_id=tenant_id,
        kind="file_scan",
        resource_type="file",
        resource_id=str(uuid.uuid4()),
        initiator_type="member",
        initiator_id=tenant_membership_id,
        expected_resource_version=1,
        processed=0,
        succeeded=0,
        failed=0,
        status="pending",
        attempt=0,
        lease_until=None,
        lease_generation=0,
        next_retry_at=None,
        error_code=None,
        created_at=current,
        updated_at=current,
        version=1,
    )

    with db.session() as session:
        session.add_all(
            (
                Tenant(
                    id=tenant_id,
                    code=f"acme-h1c-{suffix}",
                    name="H1C acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                User(
                    id=platform_user_id,
                    email_normalized=f"f2102h1c-{suffix}@acceptance.invalid",
                    password_hash=sec.hash_password(PASSWORD),
                    mfa_secret_ref=keyring.encrypt(
                        secret,
                        context=f"user-mfa:{platform_user_id}",
                    ),
                    disabled=False,
                ),
                User(
                    id=tenant_user_id,
                    email_normalized=f"f2102h1c-m-{suffix}@acceptance.invalid",
                    password_hash=sec.hash_password(PASSWORD),
                    mfa_secret_ref=None,
                    disabled=False,
                ),
            )
        )
        session.flush()
        platform_membership = PlatformMembership(
            id=platform_membership_id,
            user_id=platform_user_id,
            display_name="H1C Platform Operator",
            status="active",
            authz_version=1,
        )
        platform_role = PlatformRole(
            code=f"f2102h1c-{suffix}",
            name="H1C Platform Command",
            enabled=True,
        )
        tenant_membership = Membership(
            id=tenant_membership_id,
            tenant_id=tenant_id,
            user_id=tenant_user_id,
            login_name="h1c-m",
            display_name="H1C M",
            status="active",
            authz_version=1,
        )
        session.add_all((platform_membership, platform_role, tenant_membership))
        session.flush()
        for permission in (
            "platform.jobs.read",
            "platform.jobs.cancel",
            "platform.jobs.retry",
            "platform.tenant.update",
        ):
            session.add(
                PlatformRolePermission(
                    role_id=platform_role.id,
                    permission_code=permission,
                )
            )
        session.add(
            PlatformMemberRole(
                platform_membership_id=platform_membership.id,
                role_id=platform_role.id,
            )
        )
        session.add_all((domain_a, domain_b))
        session.flush()
        session.add(shared_tenant_job)
        session.add_all((pending, failed, unknown))
        session.commit()

    return {
        "database": database,
        "tenant_code": f"acme-h1c-{suffix}",
        "platform_email": f"f2102h1c-{suffix}@acceptance.invalid",
        "platform_password": PASSWORD,
        "platform_totp_secret": secret,
        "platform_membership_id": platform_membership_id,
        "domain_a_id": domain_a.id,
        "domain_b_id": domain_b.id,
        "pending_job_id": pending.id,
        "failed_job_id": failed.id,
        "unknown_job_id": unknown.id,
        "shared_job_id": pending.id,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", required=True, type=Path)
    args = parser.parse_args()
    result = seed()
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    os.chmod(args.result, 0o600)
    print(json.dumps({"result": str(args.result), "database": result["database"]}))


if __name__ == "__main__":
    main()
