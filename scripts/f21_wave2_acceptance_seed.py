"""Seed one isolated dataset for the F21 Wave-2 combined acceptance."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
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
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    Tenant,
    TenantDomain,
    User,
)
from app.modules.platform_jobs.models import PlatformJobRun
from f21_wave2_acceptance_common import (
    python_script_command,
    require_isolated_test_database,
)

ROOT = Path(__file__).resolve().parents[1]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _domain(*, tenant_id: str, suffix: str) -> TenantDomain:
    host = f"wave2-{suffix}.example"
    return TenantDomain(
        tenant_id=tenant_id,
        host=host,
        verification_hash=hashlib.sha256(
            f"wa-domain-verification={uuid.uuid4()}".encode()
        ).hexdigest(),
        verified_at=None,
        enabled=False,
    )


def _job(
    *,
    domain: TenantDomain,
    membership_id: str,
    status: str,
    now: datetime,
) -> PlatformJobRun:
    running = status == "running"
    failed = status == "failed"
    succeeded = status == "succeeded"
    return PlatformJobRun(
        kind="domain_verification",
        resource_type="domain",
        resource_id=domain.id,
        initiator_type="platform_member",
        initiator_id=membership_id,
        expected_resource_version=domain.version,
        result_resource_type="domain" if succeeded else None,
        result_resource_id=domain.id if succeeded else None,
        processed=1 if succeeded or failed else 0,
        succeeded=1 if succeeded else 0,
        failed=1 if failed else 0,
        status=status,
        attempt=5 if failed else (1 if running else 0),
        lease_until=now + timedelta(minutes=5) if running else None,
        retry_of_job_id=None,
        cancel_requested_at=None,
        cancel_requested_by=None,
        lease_generation=1 if running else 0,
        next_retry_at=None,
        error_code="DNS_RETRY_EXHAUSTED" if failed else None,
        created_at=now,
        updated_at=now,
        version=1,
    )


def _seed_platform_jobs(settings: Settings) -> dict[str, Any]:
    keyring = SecretKeyring.from_settings(settings)
    suffix = uuid.uuid4().hex[:8]
    password = "wave2-platform-acceptance-123"
    totp_secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    tenant_id = str(uuid.uuid4())
    now = _now()
    permissions = (
        "platform.tenant.read",
        "platform.tenant.update",
        "platform.jobs.read",
        "platform.jobs.cancel",
        "platform.jobs.retry",
    )
    with db.session() as session:
        user = User(
            id=user_id,
            email_normalized=f"wave2-platform-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            mfa_secret_ref=keyring.encrypt(
                totp_secret,
                context=f"user-mfa:{user_id}",
            ),
            disabled=False,
        )
        membership = PlatformMembership(
            id=membership_id,
            user_id=user_id,
            display_name="F21 Wave-2 Platform Operator",
            status="active",
            authz_version=1,
        )
        role = PlatformRole(
            id=role_id,
            code=f"wave2-platform-{suffix}",
            name="F21 Wave-2 platform Job operator",
            enabled=True,
        )
        tenant = Tenant(
            id=tenant_id,
            code=f"wave2-platform-{suffix}",
            name="F21 Wave-2 Platform Job tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        session.add_all((user, tenant))
        session.flush()
        session.add_all((membership, role))
        session.flush()
        session.add_all(
            [
                PlatformRolePermission(
                    role_id=role_id,
                    permission_code=code,
                )
                for code in permissions
            ]
        )
        session.add(
            PlatformMemberRole(
                platform_membership_id=membership_id,
                role_id=role_id,
            )
        )
        session.flush()

        pending_domain = _domain(tenant_id=tenant_id, suffix=f"pending-{suffix}")
        running_domain = _domain(tenant_id=tenant_id, suffix=f"running-{suffix}")
        failed_domain = _domain(tenant_id=tenant_id, suffix=f"failed-{suffix}")
        succeeded_domain = _domain(
            tenant_id=tenant_id,
            suffix=f"succeeded-{suffix}",
        )
        succeeded_domain.verified_at = now
        succeeded_domain.enabled = True
        succeeded_domain.version = 2
        session.add_all(
            (
                pending_domain,
                running_domain,
                failed_domain,
                succeeded_domain,
            )
        )
        session.flush()
        jobs = {
            "pending": _job(
                domain=pending_domain,
                membership_id=membership_id,
                status="pending",
                now=now,
            ),
            "running": _job(
                domain=running_domain,
                membership_id=membership_id,
                status="running",
                now=now,
            ),
            "failed": _job(
                domain=failed_domain,
                membership_id=membership_id,
                status="failed",
                now=now,
            ),
            "succeeded": _job(
                domain=succeeded_domain,
                membership_id=membership_id,
                status="succeeded",
                now=now,
            ),
        }
        session.add_all(jobs.values())
        session.commit()
        return {
            "tenant_id": tenant_id,
            "email": user.email_normalized,
            "password": password,
            "totp_secret": totp_secret,
            "membership_id": membership_id,
            "jobs": {
                key: {
                    "id": row.id,
                    "version": row.version,
                    "domain_id": row.resource_id,
                    "status": row.status,
                    "error_code": row.error_code,
                }
                for key, row in jobs.items()
            },
        }


def _run_seed(script: Path, work_dir: Path) -> dict[str, Any]:
    if not script.is_file():
        raise SystemExit(
            f"missing accepted feature seed {script}; run after Wave-2 integration"
        )
    output = work_dir / f"{script.stem}.json"
    args: list[object] = ["--output", output]
    if script.name == "f21_01ef_acceptance_seed.py":
        args.extend(("--log-dir", work_dir / "logs"))
    subprocess.run(
        python_script_command(script, *args),
        check=True,
        env=os.environ.copy(),
    )
    return json.loads(output.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("/tmp/f21-wave2-seed.json"))
    parser.add_argument("--work-dir", type=Path, default=Path("/tmp/f21-wave2-seed"))
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    require_isolated_test_database(database_url)
    args.work_dir.mkdir(parents=True, exist_ok=True)

    platform = _seed_platform_jobs(Settings())
    observability = _run_seed(
        ROOT / "scripts" / "f21_01ef_acceptance_seed.py",
        args.work_dir,
    )
    manual = _run_seed(
        ROOT / "scripts" / "f2102_manual_reconciliation_acceptance_seed.py",
        args.work_dir,
    )
    evidence = {
        "platform": platform,
        "observability": observability,
        "manual": manual,
        "work_dir": str(args.work_dir),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "platform_email": platform["email"],
                "platform_jobs": {
                    key: value["id"] for key, value in platform["jobs"].items()
                },
                "manual_message_id": manual["primary"]["message_id"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
