"""F21.02-H1C-A Platform Job DNS TXT verification."""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.dns.client import DnsResolutionError
from app.modules.identity import security as sec
from app.modules.identity.models import (
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    Tenant,
    TenantDomain,
    User,
)
from app.modules.identity.services.common import now
from app.modules.platform_jobs.domain_verification import (
    DOMAIN_TXT_PREFIX,
    DOMAIN_VERIFICATION_KIND,
    process_next_domain_verification,
)
from app.modules.platform_jobs.models import PlatformJobRun


@dataclass
class _Resolver:
    values: tuple[str, ...] = ()
    error: DnsResolutionError | None = None
    calls: list[str] = field(default_factory=list)

    def resolve_txt(self, host: str) -> tuple[str, ...]:
        self.calls.append(host)
        if self.error is not None:
            raise self.error
        return self.values


def _seed_job(
    db_engine,
    tenant_id: str,
    *,
    host: str,
    target: str,
    initiator_id: str | None = None,
    status: str = "pending",
    attempt: int = 0,
    next_retry_at=None,
) -> tuple[str, str]:
    domain_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        if initiator_id is None:
            user_id = str(uuid.uuid4())
            session.add(
                User(
                    id=user_id,
                    email_normalized=f"worker-{uuid.uuid4().hex}@example.com",
                    password_hash=sec.hash_password("worker-password"),
                    disabled=False,
                )
            )
            session.flush()
            membership = PlatformMembership(
                user_id=user_id,
                display_name="Worker Initiator",
                status="active",
                authz_version=1,
            )
            role = PlatformRole(
                code=f"worker-role-{uuid.uuid4().hex}",
                name="Worker Role",
                enabled=True,
            )
            session.add_all((membership, role))
            session.flush()
            session.add(
                PlatformRolePermission(
                    role_id=role.id,
                    permission_code="platform.tenant.update",
                )
            )
            session.add(
                PlatformMemberRole(
                    platform_membership_id=membership.id,
                    role_id=role.id,
                )
            )
            initiator_id = membership.id
        domain = TenantDomain(
            tenant_id=tenant_id,
            id=domain_id,
            host=host,
            verification_hash=sec.token_hash(target),
            verified_at=None,
            enabled=False,
        )
        session.add(domain)
        session.flush()
        job = PlatformJobRun(
            id=job_id,
            kind=DOMAIN_VERIFICATION_KIND,
            resource_type="domain",
            resource_id=domain_id,
            initiator_type="platform_member",
            initiator_id=initiator_id,
            expected_resource_version=domain.version,
            status=status,
            processed=0,
            succeeded=0,
            failed=0,
            attempt=attempt,
            lease_until=None,
            lease_generation=attempt,
            next_retry_at=next_retry_at,
            error_code=None,
        )
        session.add(job)
        session.commit()
    return job_id, domain_id


def _state(db_engine, tenant_id: str, job_id: str, domain_id: str):
    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        domain = session.get(TenantDomain, (tenant_id, domain_id))
        assert job is not None and domain is not None
        return job, domain


def test_worker_verifies_matching_txt_and_activates_domain(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="verify.example",
        target="abc123",
    )
    resolver = _Resolver(
        values=(
            "unrelated",
            f"{DOMAIN_TXT_PREFIX}abc123",
        )
    )

    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == ["verify.example"]
    assert job.status == "succeeded"
    assert (job.processed, job.succeeded, job.failed) == (1, 1, 0)
    assert job.attempt == 1
    assert job.error_code is None
    assert job.result_resource_type == "domain"
    assert job.result_resource_id == domain_id
    assert domain.verified_at is not None
    assert domain.enabled is True
    assert domain.version == 2


def test_worker_rechecks_initiator_permission_before_dns(
    db_engine,
    make_tenant,
    platform_actor,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="revoked-initiator.example",
        target="revoked",
        initiator_id=platform_actor["membership_id"],
    )
    with Session(db_engine) as session:
        grant = session.execute(
            select(PlatformRolePermission).where(
                PlatformRolePermission.role_id == platform_actor["role_id"],
                PlatformRolePermission.permission_code == "platform.tenant.update",
            )
        ).scalar_one()
        session.delete(grant)
        session.commit()

    resolver = _Resolver(values=(f"{DOMAIN_TXT_PREFIX}revoked",))
    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == []
    assert job.status == "failed"
    assert job.error_code == "INITIATOR_PERMISSION_REVOKED"
    assert domain.verified_at is None
    assert domain.enabled is False


def test_worker_rechecks_initiator_permission_before_activation(
    db_engine,
    make_tenant,
    platform_actor,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="revoked-during-dns.example",
        target="revoked-late",
        initiator_id=platform_actor["membership_id"],
    )

    class RevokingResolver(_Resolver):
        def resolve_txt(self, host: str) -> tuple[str, ...]:
            self.calls.append(host)
            with Session(db_engine) as session:
                grant = session.execute(
                    select(PlatformRolePermission).where(
                        PlatformRolePermission.role_id == platform_actor["role_id"],
                        PlatformRolePermission.permission_code
                        == "platform.tenant.update",
                    )
                ).scalar_one()
                session.delete(grant)
                session.commit()
            return (f"{DOMAIN_TXT_PREFIX}revoked-late",)

    resolver = RevokingResolver()
    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == ["revoked-during-dns.example"]
    assert job.status == "failed"
    assert job.error_code == "INITIATOR_PERMISSION_REVOKED"
    assert domain.verified_at is None
    assert domain.enabled is False


def test_missing_txt_retries_without_activating_domain(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    observed_at = now()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="retry.example",
        target="expected",
    )

    assert process_next_domain_verification(
        resolver=_Resolver(values=("unrelated",)),
        settings=Settings(app_env="test"),
        now=observed_at,
        retry_delay_seconds=60,
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "retrying"
    assert job.attempt == 1
    assert job.error_code == "DNS_TXT_NOT_FOUND"
    assert job.next_retry_at == observed_at + timedelta(seconds=60)
    assert job.lease_until is None
    assert (job.processed, job.succeeded, job.failed) == (0, 0, 0)
    assert domain.verified_at is None
    assert domain.enabled is False


def test_fifth_dns_failure_exhausts_without_activating_domain(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    observed_at = now()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="exhausted.example",
        target="expected",
        status="retrying",
        attempt=4,
        next_retry_at=observed_at - timedelta(seconds=1),
    )

    assert process_next_domain_verification(
        resolver=_Resolver(error=DnsResolutionError("DNS_TIMEOUT")),
        settings=Settings(app_env="test"),
        now=observed_at,
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "failed"
    assert job.attempt == 5
    assert job.error_code == "DNS_RETRY_EXHAUSTED"
    assert (job.processed, job.succeeded, job.failed) == (1, 0, 1)
    assert job.next_retry_at is None
    assert domain.verified_at is None
    assert domain.enabled is False


def test_second_worker_finds_no_second_job_after_success(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, _domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="once.example",
        target="once",
    )
    resolver = _Resolver(values=(f"{DOMAIN_TXT_PREFIX}once",))
    settings = Settings(app_env="test")

    assert process_next_domain_verification(resolver=resolver, settings=settings)
    assert not process_next_domain_verification(resolver=resolver, settings=settings)
    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None and job.succeeded == 1
    assert len(resolver.calls) == 1


def test_stale_generation_cannot_write_verified_state(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="stale-generation.example",
        target="stale",
    )

    class MutatingResolver(_Resolver):
        def resolve_txt(self, host: str) -> tuple[str, ...]:
            with Session(db_engine) as session:
                current = session.get(PlatformJobRun, job_id)
                assert current is not None
                current.lease_generation += 1
                current.version += 1
                session.commit()
            return (f"{DOMAIN_TXT_PREFIX}stale",)

    assert process_next_domain_verification(
        resolver=MutatingResolver(),
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "running"
    assert job.succeeded == 0
    assert domain.verified_at is None
    assert domain.enabled is False


def test_changed_domain_version_fails_without_activating(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="changed-domain.example",
        target="changed",
    )

    class MutatingResolver(_Resolver):
        def resolve_txt(self, host: str) -> tuple[str, ...]:
            with Session(db_engine) as session:
                domain = session.get(TenantDomain, (tenant["id"], domain_id))
                assert domain is not None
                domain.version += 1
                session.commit()
            return (f"{DOMAIN_TXT_PREFIX}changed",)

    assert process_next_domain_verification(
        resolver=MutatingResolver(),
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "failed"
    assert job.error_code == "DOMAIN_VERSION_CHANGED"
    assert (job.processed, job.succeeded, job.failed) == (1, 0, 1)
    assert domain.verified_at is None
    assert domain.enabled is False


def test_inactive_tenant_fails_without_dns_query(
    db_engine,
    make_tenant,
):
    tenant = make_tenant(status="suspended")
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="inactive.example",
        target="inactive",
    )
    resolver = _Resolver(values=(f"{DOMAIN_TXT_PREFIX}inactive",))

    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "failed"
    assert job.error_code == "TENANT_NOT_ACTIVE"
    assert resolver.calls == []
    assert domain.verified_at is None
    assert domain.enabled is False


def test_tenant_suspended_during_dns_query_cannot_activate_domain(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="suspended-during-query.example",
        target="suspended",
    )

    class SuspendingResolver(_Resolver):
        def resolve_txt(self, host: str) -> tuple[str, ...]:
            self.calls.append(host)
            with Session(db_engine) as session:
                current = session.get(Tenant, tenant["id"])
                assert current is not None
                current.status = "suspended"
                session.commit()
            return (f"{DOMAIN_TXT_PREFIX}suspended",)

    resolver = SuspendingResolver()
    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == ["suspended-during-query.example"]
    assert job.status == "failed"
    assert job.error_code == "TENANT_NOT_ACTIVE"
    assert domain.verified_at is None
    assert domain.enabled is False


def test_expired_fifth_attempt_is_failed_without_sixth_dns_query(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    observed_at = now()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="crashed-after-fifth.example",
        target="fifth",
        status="running",
        attempt=5,
    )
    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None
        job.lease_until = observed_at - timedelta(seconds=1)
        session.commit()
    resolver = _Resolver(values=(f"{DOMAIN_TXT_PREFIX}fifth",))

    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
        now=observed_at,
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == []
    assert job.status == "failed"
    assert job.attempt == 5
    assert job.error_code == "DNS_RETRY_EXHAUSTED"
    assert domain.verified_at is None
    assert domain.enabled is False


def test_active_running_cancel_request_skips_dns_and_cancels(
    db_engine,
    make_tenant,
    platform_actor,
):
    tenant = make_tenant()
    observed_at = now()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="cancel-active.example",
        target="cancelled",
        status="running",
        attempt=1,
    )
    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None
        job.lease_until = observed_at + timedelta(minutes=5)
        job.cancel_requested_at = observed_at
        job.cancel_requested_by = platform_actor["membership_id"]
        session.commit()
    resolver = _Resolver(values=(f"{DOMAIN_TXT_PREFIX}cancelled",))

    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
        now=observed_at,
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == []
    assert job.status == "cancelled"
    assert (job.processed, job.succeeded, job.failed) == (0, 0, 0)
    assert job.error_code == "JOB_CANCELLED"
    assert job.cancel_requested_at == observed_at
    assert domain.verified_at is None
    assert domain.enabled is False


def test_cancel_during_dns_prevents_domain_activation(
    db_engine,
    make_tenant,
    platform_actor,
):
    tenant = make_tenant()
    observed_at = now()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="cancel-after-dns.example",
        target="after-dns",
    )

    class CancellingResolver(_Resolver):
        def resolve_txt(self, host: str) -> tuple[str, ...]:
            self.calls.append(host)
            with Session(db_engine) as session:
                job = session.get(PlatformJobRun, job_id)
                assert job is not None
                job.cancel_requested_at = observed_at
                job.cancel_requested_by = platform_actor["membership_id"]
                job.version += 1
                session.commit()
            return (f"{DOMAIN_TXT_PREFIX}after-dns",)

    resolver = CancellingResolver()
    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
        now=observed_at,
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == ["cancel-after-dns.example"]
    assert job.status == "cancelled"
    assert job.error_code == "JOB_CANCELLED"
    assert domain.verified_at is None
    assert domain.enabled is False


def test_expired_cancel_requested_lease_cancels_without_dns(
    db_engine,
    make_tenant,
    platform_actor,
):
    tenant = make_tenant()
    observed_at = now()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="cancel-expired.example",
        target="expired-cancel",
        status="running",
        attempt=3,
    )
    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None
        job.lease_until = observed_at - timedelta(seconds=1)
        job.cancel_requested_at = observed_at - timedelta(seconds=2)
        job.cancel_requested_by = platform_actor["membership_id"]
        session.commit()

    resolver = _Resolver(values=(f"{DOMAIN_TXT_PREFIX}expired-cancel",))
    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
        now=observed_at,
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert resolver.calls == []
    assert job.status == "cancelled"
    assert job.error_code == "JOB_CANCELLED"
    assert job.lease_until is None
    assert domain.verified_at is None


def test_dns_timeout_retry_preserves_error_and_domain(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="timeout.example",
        target="timeout",
    )

    assert process_next_domain_verification(
        resolver=_Resolver(error=DnsResolutionError("DNS_TIMEOUT")),
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "retrying"
    assert job.error_code == "DNS_TIMEOUT"
    assert job.attempt == 1
    assert domain.verified_at is None
    assert domain.enabled is False


def test_already_verified_domain_completes_idempotently(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="already.example",
        target="already",
    )
    with Session(db_engine) as session:
        domain = session.get(TenantDomain, (tenant["id"], domain_id))
        assert domain is not None
        domain.verified_at = now()
        domain.enabled = True
        domain.version += 1
        session.commit()

    resolver = _Resolver()
    assert process_next_domain_verification(
        resolver=resolver,
        settings=Settings(app_env="test"),
    )

    job, domain = _state(db_engine, tenant["id"], job_id, domain_id)
    assert job.status == "succeeded"
    assert job.succeeded == 1
    assert resolver.calls == []
    assert domain.enabled is True
    assert domain.version == 2


def test_missing_domain_is_terminal_failure(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="deleted.example",
        target="deleted",
    )
    with Session(db_engine) as session:
        domain = session.get(TenantDomain, (tenant["id"], domain_id))
        assert domain is not None
        session.delete(domain)
        session.commit()

    assert process_next_domain_verification(
        resolver=_Resolver(),
        settings=Settings(app_env="test"),
    )

    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None
        assert job.status == "failed"
        assert job.error_code == "DOMAIN_NOT_FOUND"


def test_invalid_job_resource_is_terminal_failure(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    job_id, domain_id = _seed_job(
        db_engine,
        tenant["id"],
        host="resource.example",
        target="resource",
    )
    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None
        job.resource_type = "template_version"
        session.commit()

    assert process_next_domain_verification(
        resolver=_Resolver(),
        settings=Settings(app_env="test"),
    )

    with Session(db_engine) as session:
        job = session.get(PlatformJobRun, job_id)
        domain = session.get(TenantDomain, (tenant["id"], domain_id))
        assert job is not None and domain is not None
        assert job.status == "failed"
        assert job.error_code == "DOMAIN_RESOURCE_INVALID"
        assert domain.verified_at is None


def test_worker_rejects_unbounded_lease_and_retry_values(
    db_engine,
    make_tenant,
):
    tenant = make_tenant()
    _seed_job(
        db_engine,
        tenant["id"],
        host="bounds.example",
        target="bounds",
    )
    settings = Settings(app_env="test")
    with pytest.raises(ValueError, match="lease_seconds"):
        process_next_domain_verification(
            resolver=_Resolver(),
            settings=settings,
            lease_seconds=29,
        )
    with pytest.raises(ValueError, match="retry_delay_seconds"):
        process_next_domain_verification(
            resolver=_Resolver(),
            settings=settings,
            retry_delay_seconds=0,
        )
