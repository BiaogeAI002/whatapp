"""F21.02-H1C-A trusted DNS TXT verification for Platform Jobs."""

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select

from app import db
from app.core.config import Settings
from app.integrations.dns.client import DnsResolutionError, DnsTxtResolver
from app.modules.identity import security as sec
from app.modules.identity.models import Tenant, TenantDomain
from app.modules.platform_jobs.authorization import platform_member_has_permission
from app.modules.platform_jobs.models import PlatformJobRun

DOMAIN_VERIFICATION_KIND = "domain_verification"
DOMAIN_TXT_PREFIX = "wa-domain-verification="
MAX_DNS_ATTEMPTS = 5
DEFAULT_LEASE_SECONDS = 60
DEFAULT_RETRY_SECONDS = 60


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class _Claim:
    job_id: str
    generation: int
    attempt: int
    exhausted: bool = False
    cancelled: bool = False


@dataclass(frozen=True)
class _DomainContext:
    tenant_id: str
    domain_id: str
    host: str
    verification_hash: str
    expected_version: int
    already_verified: bool


def _mark_cancelled(job: PlatformJobRun, *, now: datetime) -> None:
    job.status = "cancelled"
    job.error_code = "JOB_CANCELLED"
    job.lease_until = None
    job.next_retry_at = None
    job.version += 1
    job.updated_at = now


def _cancel_if_requested(claim: _Claim, *, now: datetime) -> bool:
    with db.session() as session:
        job = session.execute(
            select(PlatformJobRun)
            .where(
                PlatformJobRun.id == claim.job_id,
                PlatformJobRun.status == "running",
                PlatformJobRun.lease_generation == claim.generation,
                PlatformJobRun.attempt == claim.attempt,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if job is None or job.cancel_requested_at is None:
            return False
        _mark_cancelled(job, now=now)
        session.commit()
        return True


def _claim_next(
    *,
    now: datetime,
    lease_seconds: int,
) -> _Claim | None:
    with db.session() as session:
        job = session.execute(
            select(PlatformJobRun)
            .where(
                PlatformJobRun.kind == DOMAIN_VERIFICATION_KIND,
                or_(
                    and_(
                        PlatformJobRun.status == "running",
                        PlatformJobRun.cancel_requested_at.is_not(None),
                    ),
                    PlatformJobRun.status == "pending",
                    and_(
                        PlatformJobRun.status == "retrying",
                        or_(
                            PlatformJobRun.next_retry_at.is_(None),
                            PlatformJobRun.next_retry_at <= now,
                        ),
                    ),
                    and_(
                        PlatformJobRun.status == "running",
                        PlatformJobRun.lease_until.is_not(None),
                        PlatformJobRun.lease_until <= now,
                    ),
                ),
            )
            .order_by(PlatformJobRun.created_at, PlatformJobRun.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        if job is None:
            return None
        if job.cancel_requested_at is not None:
            _mark_cancelled(job, now=now)
            session.commit()
            return _Claim(
                job_id=job.id,
                generation=job.lease_generation,
                attempt=job.attempt,
                cancelled=True,
            )
        if job.status == "running" and job.attempt >= MAX_DNS_ATTEMPTS:
            # 租约在第五次 I/O 后过期时直接终结，避免崩溃恢复触发第六次 DNS 查询。
            job.status = "failed"
            job.processed = 1
            job.succeeded = 0
            job.failed = 1
            job.error_code = "DNS_RETRY_EXHAUSTED"
            job.lease_until = None
            job.next_retry_at = None
            job.version += 1
            job.updated_at = now
            session.commit()
            return _Claim(
                job_id=job.id,
                generation=job.lease_generation,
                attempt=job.attempt,
                exhausted=True,
            )
        job.status = "running"
        job.attempt += 1
        job.lease_until = now + timedelta(seconds=lease_seconds)
        job.lease_generation += 1
        job.next_retry_at = None
        job.error_code = None
        job.version += 1
        session.commit()
        return _Claim(
            job_id=job.id,
            generation=job.lease_generation,
            attempt=job.attempt,
        )


def _load_context(claim: _Claim) -> tuple[_DomainContext | None, str | None]:
    with db.session() as session:
        job = session.get(PlatformJobRun, claim.job_id)
        if job is None:
            return None, "PLATFORM_JOB_NOT_FOUND"
        if job.resource_type != "domain":
            return None, "DOMAIN_RESOURCE_INVALID"
        if (
            job.initiator_type != "platform_member"
            or not platform_member_has_permission(
                session,
                job.initiator_id,
                "platform.tenant.update",
            )
        ):
            return None, "INITIATOR_PERMISSION_REVOKED"
        domain = session.execute(
            select(TenantDomain).where(TenantDomain.id == job.resource_id)
        ).scalar_one_or_none()
        if domain is None:
            return None, "DOMAIN_NOT_FOUND"
        tenant = session.get(Tenant, domain.tenant_id)
        if tenant is None or tenant.status != "active":
            return None, "TENANT_NOT_ACTIVE"
        if not domain.verification_hash:
            return None, "DOMAIN_VERIFICATION_INVALID"
        return (
            _DomainContext(
                tenant_id=domain.tenant_id,
                domain_id=domain.id,
                host=domain.host,
                verification_hash=domain.verification_hash,
                expected_version=job.expected_resource_version,
                already_verified=domain.verified_at is not None,
            ),
            None,
        )


def _finish_job(
    claim: _Claim,
    *,
    now: datetime,
    failed: bool,
    error_code: str | None,
    result_domain: bool = False,
) -> bool:
    with db.session() as session:
        job = session.execute(
            select(PlatformJobRun)
            .where(
                PlatformJobRun.id == claim.job_id,
                PlatformJobRun.status == "running",
                PlatformJobRun.lease_generation == claim.generation,
                PlatformJobRun.attempt == claim.attempt,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if job is None:
            return False
        if job.cancel_requested_at is not None:
            _mark_cancelled(job, now=now)
            session.commit()
            return True
        job.status = "failed" if failed else "succeeded"
        job.processed = 1
        job.succeeded = 0 if failed else 1
        job.failed = 1 if failed else 0
        job.error_code = error_code
        job.lease_until = None
        job.next_retry_at = None
        if result_domain:
            job.result_resource_type = job.resource_type
            job.result_resource_id = job.resource_id
        job.version += 1
        job.updated_at = now
        session.commit()
        return True


def _retry_job(
    claim: _Claim,
    *,
    now: datetime,
    retry_delay_seconds: int,
    error_code: str,
) -> bool:
    with db.session() as session:
        job = session.execute(
            select(PlatformJobRun)
            .where(
                PlatformJobRun.id == claim.job_id,
                PlatformJobRun.status == "running",
                PlatformJobRun.lease_generation == claim.generation,
                PlatformJobRun.attempt == claim.attempt,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if job is None:
            return False
        if job.cancel_requested_at is not None:
            _mark_cancelled(job, now=now)
            session.commit()
            return True
        job.status = "retrying"
        job.error_code = error_code
        job.next_retry_at = now + timedelta(seconds=retry_delay_seconds)
        job.lease_until = None
        job.version += 1
        job.updated_at = now
        session.commit()
        return True


def _finalize_success(
    claim: _Claim,
    context: _DomainContext,
    *,
    now: datetime,
) -> bool:
    with db.session() as session:
        job = session.execute(
            select(PlatformJobRun)
            .where(
                PlatformJobRun.id == claim.job_id,
                PlatformJobRun.status == "running",
                PlatformJobRun.lease_generation == claim.generation,
                PlatformJobRun.attempt == claim.attempt,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if job is None:
            return False
        if job.cancel_requested_at is not None:
            _mark_cancelled(job, now=now)
            session.commit()
            return True
        if (
            job.initiator_type != "platform_member"
            or not platform_member_has_permission(
                session,
                job.initiator_id,
                "platform.tenant.update",
            )
        ):
            session.rollback()
            return _finish_job(
                claim,
                now=now,
                failed=True,
                error_code="INITIATOR_PERMISSION_REVOKED",
            )
        domain = session.execute(
            select(TenantDomain)
            .where(
                TenantDomain.tenant_id == context.tenant_id,
                TenantDomain.id == context.domain_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if domain is None:
            session.rollback()
            return _finish_job(
                claim,
                now=now,
                failed=True,
                error_code="DOMAIN_NOT_FOUND",
            )
        tenant = session.execute(
            select(Tenant)
            .where(Tenant.id == context.tenant_id, Tenant.status == "active")
            .with_for_update()
        ).scalar_one_or_none()
        if tenant is None:
            job.status = "failed"
            job.processed = 1
            job.succeeded = 0
            job.failed = 1
            job.error_code = "TENANT_NOT_ACTIVE"
            job.lease_until = None
            job.next_retry_at = None
            job.version += 1
            job.updated_at = now
            session.commit()
            return True
        if domain.verified_at is not None:
            job.status = "succeeded"
            job.processed = 1
            job.succeeded = 1
            job.failed = 0
            job.result_resource_type = "domain"
            job.result_resource_id = domain.id
            job.error_code = None
            job.lease_until = None
            job.next_retry_at = None
            job.version += 1
            job.updated_at = now
            session.commit()
            return True
        if domain.version != context.expected_version:
            job.status = "failed"
            job.processed = 1
            job.succeeded = 0
            job.failed = 1
            job.error_code = "DOMAIN_VERSION_CHANGED"
            job.lease_until = None
            job.next_retry_at = None
            job.version += 1
            job.updated_at = now
            session.commit()
            return True

        domain.verified_at = now
        domain.enabled = True
        domain.version += 1
        domain.updated_at = now
        job.status = "succeeded"
        job.processed = 1
        job.succeeded = 1
        job.failed = 0
        job.result_resource_type = "domain"
        job.result_resource_id = domain.id
        job.error_code = None
        job.lease_until = None
        job.next_retry_at = None
        job.version += 1
        job.updated_at = now
        session.commit()
        return True


def process_next_domain_verification(
    *,
    resolver: DnsTxtResolver,
    settings: Settings,
    now: datetime | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    retry_delay_seconds: int = DEFAULT_RETRY_SECONDS,
) -> bool:
    """Claim one domain job, query TXT outside the transaction and apply fenced evidence."""

    if not 30 <= lease_seconds <= 3600:
        raise ValueError("lease_seconds must be between 30 and 3600")
    if not 1 <= retry_delay_seconds <= 86_400:
        raise ValueError("retry_delay_seconds must be between 1 and 86400")
    observed_at = now or _now()
    claim = _claim_next(now=observed_at, lease_seconds=lease_seconds)
    if claim is None:
        return False
    if claim.exhausted or claim.cancelled:
        return True
    if _cancel_if_requested(claim, now=observed_at):
        return True
    context, permanent_error = _load_context(claim)
    if permanent_error is not None:
        _finish_job(
            claim,
            now=observed_at,
            failed=True,
            error_code=permanent_error,
        )
        return True
    assert context is not None
    if context.already_verified:
        _finish_job(
            claim,
            now=observed_at,
            failed=False,
            error_code=None,
            result_domain=True,
        )
        return True

    try:
        values = resolver.resolve_txt(context.host)
    except DnsResolutionError as exc:
        if claim.attempt >= MAX_DNS_ATTEMPTS:
            _finish_job(
                claim,
                now=observed_at,
                failed=True,
                error_code="DNS_RETRY_EXHAUSTED",
            )
        else:
            _retry_job(
                claim,
                now=observed_at,
                retry_delay_seconds=retry_delay_seconds,
                error_code=exc.code,
            )
        return True

    matched = False
    for value in values:
        cleaned = value.strip()
        if not cleaned.startswith(DOMAIN_TXT_PREFIX):
            continue
        token = cleaned[len(DOMAIN_TXT_PREFIX) :]
        if token and hmac.compare_digest(
            sec.token_hash(token),
            context.verification_hash,
        ):
            matched = True
            break
    if matched:
        _finalize_success(claim, context, now=observed_at)
        return True
    if claim.attempt >= MAX_DNS_ATTEMPTS:
        _finish_job(
            claim,
            now=observed_at,
            failed=True,
            error_code="DNS_RETRY_EXHAUSTED",
        )
    else:
        _retry_job(
            claim,
            now=observed_at,
            retry_delay_seconds=retry_delay_seconds,
            error_code="DNS_TXT_NOT_FOUND",
        )
    return True
