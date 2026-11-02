"""Seed and execute F21.02-G external connection Job recovery acceptance."""

import argparse
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyotp
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.integrations.providers.base import ProviderError
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.connections.service import (
    ConnectionJobClaim,
    _claim_next_connection_job,
    _finish_connection_claim,
    check_connection,
    process_next_connection_job,
    revoke_connection,
)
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


def _actor(
    keyring: SecretKeyring,
    *,
    tenant_id: str,
    suffix: str,
    label: str,
    password: str,
    codes: tuple[str, ...],
) -> dict:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    user = User(
        id=user_id,
        email_normalized=f"f2102g-{suffix}-{label}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
        disabled=False,
    )
    member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user_id,
        login_name=f"f2102g-{label}",
        display_name=f"F21.02-G {label}",
        status="active",
        authz_version=1,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name=f"f2102g-{label}-{suffix}",
        enabled=True,
    )
    return {
        "user": user,
        "member": member,
        "role": role,
        "secret": secret,
        "permissions": [
            RolePermission(
                tenant_id=tenant_id,
                role_id=role.id,
                permission_code=code,
            )
            for code in codes
        ],
    }


def _force_retry_due(tenant_id: str, job_id: str) -> None:
    with db.session() as session:
        run = session.get(JobRun, (tenant_id, job_id))
        assert run is not None
        run.next_retry_at = _now() - timedelta(seconds=1)
        session.commit()


class _AcceptanceAdapter:
    def __init__(self) -> None:
        self.status_calls = 0
        self.revoke_calls = 0
        self.fail_status = False
        self.fail_revoke = False

    def fetch_status(self, external_id: str) -> str:
        del external_id
        self.status_calls += 1
        if self.fail_status:
            raise ProviderError("provider_unavailable")
        return "active"

    def revoke_session(self, external_id: str) -> None:
        del external_id
        self.revoke_calls += 1
        if self.fail_revoke:
            raise ProviderError("provider_unavailable")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    suffix = uuid.uuid4().hex[:8]
    password = "f2102g-acceptance-123"
    current = _now()
    primary_tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    primary_codes = (
        "jobs.read",
        "jobs.cancel",
        "jobs.retry",
        "connections.read",
        "connections.update",
        "connections.revoke",
    )

    with db.session() as session:
        primary_tenant = Tenant(
            id=primary_tenant_id,
            code=f"f2102g-{suffix}",
            name="F21.02-G external connection recovery",
            status="active",
            timezone="Pacific/Honolulu",
        )
        other_tenant = Tenant(
            id=other_tenant_id,
            code=f"f2102g-other-{suffix}",
            name="F21.02-G isolation tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        operator = _actor(
            keyring,
            tenant_id=primary_tenant_id,
            suffix=suffix,
            label="operator",
            password=password,
            codes=primary_codes,
        )
        other = _actor(
            keyring,
            tenant_id=other_tenant_id,
            suffix=suffix,
            label="other",
            password=password,
            codes=("jobs.read", "connections.update", "connections.revoke"),
        )
        session.add_all(
            [
                primary_tenant,
                other_tenant,
                operator["user"],
                other["user"],
            ]
        )
        session.flush()
        session.add_all(
            [
                operator["member"],
                operator["role"],
                other["member"],
                other["role"],
            ]
        )
        session.flush()
        for actor in (operator, other):
            session.add_all(actor["permissions"])
            session.add(
                MemberRole(
                    tenant_id=actor["member"].tenant_id,
                    membership_id=actor["member"].id,
                    role_id=actor["role"].id,
                )
            )
        provider = ProviderConfig(
            tenant_id=primary_tenant_id,
            provider="evolution",
            name=f"f2102g-provider-{suffix}",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        other_provider = ProviderConfig(
            tenant_id=other_tenant_id,
            provider="evolution",
            name=f"f2102g-other-provider-{suffix}",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add_all((provider, other_provider))
        session.flush()
        primary_connection = BusinessConnection(
            tenant_id=primary_tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"f2102g-primary-{suffix}",
            name="F21.02-G revoke connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        check_connection_row = BusinessConnection(
            tenant_id=primary_tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"f2102g-check-{suffix}",
            name="F21.02-G check connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        other_connection = BusinessConnection(
            tenant_id=other_tenant_id,
            provider_config_id=other_provider.id,
            provider="evolution",
            external_business_id=f"f2102g-other-{suffix}",
            name="F21.02-G other connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        session.add_all(
            (primary_connection, check_connection_row, other_connection)
        )
        session.commit()

        primary_connection_id = primary_connection.id
        check_connection_id = check_connection_row.id
        other_connection_id = other_connection.id
        operator_member_id = operator["member"].id

    adapter = _AcceptanceAdapter()
    check_connection(
        primary_tenant_id,
        check_connection_id,
        initiator_id=operator_member_id,
    )

    def claim_once():
        return _claim_next_connection_job(primary_tenant_id, check_connection_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        claims = list(executor.map(lambda _: claim_once(), range(2)))
    claimed = [item for item in claims if isinstance(item, ConnectionJobClaim)]
    assert len(claimed) == 1
    assert sum(item is False for item in claims) == 1
    claim = claimed[0]
    assert adapter.fetch_status(claim.instance) == "active"
    assert _finish_connection_claim(
        claim,
        outcome="succeeded",
        provider_state="active",
    )

    revoke_job = revoke_connection(
        primary_tenant_id,
        primary_connection_id,
        initiator_id=operator_member_id,
    )
    adapter.fail_revoke = True
    assert process_next_connection_job(
        primary_tenant_id,
        primary_connection_id,
        settings=settings,
        adapter=adapter,
    )

    permission_job = check_connection(
        primary_tenant_id,
        check_connection_id,
        initiator_id=operator_member_id,
    )
    with db.session() as session:
        member = session.get(Membership, (primary_tenant_id, operator_member_id))
        assert member is not None
        member.status = "disabled"
        member.version += 1
        session.commit()
    permission_calls_before = adapter.status_calls
    assert process_next_connection_job(
        primary_tenant_id,
        check_connection_id,
        settings=settings,
        adapter=adapter,
    )
    assert adapter.status_calls == permission_calls_before
    with db.session() as session:
        member = session.get(Membership, (primary_tenant_id, operator_member_id))
        assert member is not None
        member.status = "active"
        member.version += 1
        session.commit()

    retry_job = check_connection(
        primary_tenant_id,
        check_connection_id,
        initiator_id=operator_member_id,
    )
    adapter.fail_status = True
    retry_calls_before = adapter.status_calls
    for _ in range(5):
        assert process_next_connection_job(
            primary_tenant_id,
            check_connection_id,
            settings=settings,
            adapter=adapter,
        )
        _force_retry_due(primary_tenant_id, retry_job["id"])

    with db.session() as session:
        primary_unknown_job = session.get(
            JobRun,
            (primary_tenant_id, revoke_job["id"]),
        )
        permission_failed_job = session.get(
            JobRun,
            (primary_tenant_id, permission_job["id"]),
        )
        retry_failed_job = session.get(
            JobRun,
            (primary_tenant_id, retry_job["id"]),
        )
        other_job = JobRun(
            tenant_id=other_tenant_id,
            kind="connection_revoke",
            resource_type="connection",
            resource_id=other_connection_id,
            initiator_type="member",
            initiator_id=other["member"].id,
            expected_resource_version=1,
            processed=1,
            succeeded=0,
            failed=1,
            status="failed",
            attempt=1,
            error_code="OTHER_TENANT_SECRET",
        )
        session.add(other_job)
        session.commit()

        assert primary_unknown_job is not None
        assert primary_unknown_job.status == "failed"
        assert primary_unknown_job.error_code == "EXTERNAL_RESULT_UNKNOWN"
        assert permission_failed_job is not None
        assert permission_failed_job.error_code == "INITIATOR_PERMISSION_REVOKED"
        assert retry_failed_job is not None
        assert retry_failed_job.attempt == 5
        assert retry_failed_job.error_code == "PROVIDER_RETRY_EXHAUSTED"

        evidence = {
            "database": database,
            "tenant_id": primary_tenant_id,
            "tenant_code": primary_tenant.code,
            "operator_username": operator["member"].login_name,
            "operator_totp_secret": operator["secret"],
            "password": password,
            "unknown_revoke_job_id": revoke_job["id"],
            "permission_failed_job_id": permission_job["id"],
            "retry_exhausted_job_id": retry_job["id"],
            "other_tenant_job_id": other_job.id,
            "concurrent_claims": len(claimed),
            "concurrent_nonclaims": sum(item is False for item in claims),
            "success_check_generation": claim.generation,
            "revoke_provider_calls": adapter.revoke_calls,
            "retry_provider_calls": adapter.status_calls - retry_calls_before,
            "permission_provider_calls": 0,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    main()
