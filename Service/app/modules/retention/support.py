"""DEC05 cleanup for terminal support access records."""

from datetime import datetime, timedelta

from sqlalchemy import delete, exists, or_, select, tuple_

from app import db
from app.modules.identity.models import (
    SupportAccessGrant,
    SupportAccessRequest,
    SupportSession,
)
from app.modules.retention.core import (
    utc_naive,
    utc_now_naive,
    validate_cleanup_args,
)


def purge_support_retention(
    *,
    retain_days: int = 90,
    batch_size: int = 1000,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Delete one bounded, FK-safe batch of terminal support access records.

    Sessions are removed before requests and grants. Pending requests never enter
    the candidate set. A grant remains while any request or session still points to
    it, even if its own retention timestamp has elapsed.
    """
    validate_cleanup_args(retain_days=retain_days, batch_size=batch_size)
    cutoff = utc_naive(now) if now is not None else utc_now_naive()
    cutoff -= timedelta(days=retain_days)

    with db.session() as session:
        session_keys = _support_session_candidates(
            session, cutoff=cutoff, batch_size=batch_size
        )
        if dry_run:
            request_keys = _support_request_candidates(
                session, cutoff=cutoff, batch_size=batch_size
            )
            grant_keys = _support_grant_candidates(
                session,
                cutoff=cutoff,
                batch_size=batch_size,
                ignored_request_keys=request_keys,
                ignored_session_keys=session_keys,
            )
            return {
                "support_sessions": len(session_keys),
                "support_access_requests": len(request_keys),
                "support_access_grants": len(grant_keys),
            }

        if session_keys:
            session.execute(
                delete(SupportSession).where(
                    tuple_(SupportSession.tenant_id, SupportSession.id).in_(
                        session_keys
                    )
                )
            )
            session.flush()

        request_keys = _support_request_candidates(
            session, cutoff=cutoff, batch_size=batch_size
        )
        if request_keys:
            session.execute(
                delete(SupportAccessRequest).where(
                    tuple_(
                        SupportAccessRequest.tenant_id,
                        SupportAccessRequest.id,
                    ).in_(request_keys)
                )
            )
            session.flush()

        grant_keys = _support_grant_candidates(
            session, cutoff=cutoff, batch_size=batch_size
        )
        if grant_keys:
            session.execute(
                delete(SupportAccessGrant).where(
                    tuple_(
                        SupportAccessGrant.tenant_id,
                        SupportAccessGrant.id,
                    ).in_(grant_keys)
                )
            )
        session.commit()
        return {
            "support_sessions": len(session_keys),
            "support_access_requests": len(request_keys),
            "support_access_grants": len(grant_keys),
        }


def _support_session_candidates(
    session,
    *,
    cutoff: datetime,
    batch_size: int,
) -> list[tuple[str, str]]:
    expiry_rows = session.execute(
        select(SupportSession.tenant_id, SupportSession.id)
        .where(
            SupportSession.status.in_(("active", "expired")),
            SupportSession.expires_at < cutoff,
        )
        .order_by(SupportSession.expires_at, SupportSession.id)
        .limit(batch_size)
    ).all()
    candidates = [(row.tenant_id, row.id) for row in expiry_rows]
    if len(candidates) >= batch_size:
        return candidates
    revoked_rows = session.execute(
        select(SupportSession.tenant_id, SupportSession.id)
        .where(
            SupportSession.status == "revoked",
            SupportSession.updated_at < cutoff,
        )
        .order_by(SupportSession.updated_at, SupportSession.id)
        .limit(batch_size - len(candidates))
    ).all()
    candidates.extend((row.tenant_id, row.id) for row in revoked_rows)
    return candidates


def _support_request_candidates(
    session,
    *,
    cutoff: datetime,
    batch_size: int,
) -> list[tuple[str, str]]:
    rows = session.execute(
        select(SupportAccessRequest.tenant_id, SupportAccessRequest.id)
        .where(
            SupportAccessRequest.decision.in_(("approved", "rejected")),
            SupportAccessRequest.updated_at < cutoff,
        )
        .order_by(SupportAccessRequest.updated_at, SupportAccessRequest.id)
        .limit(batch_size)
    ).all()
    return [(row.tenant_id, row.id) for row in rows]


def _support_grant_candidates(
    session,
    *,
    cutoff: datetime,
    batch_size: int,
    ignored_request_keys: list[tuple[str, str]] | None = None,
    ignored_session_keys: list[tuple[str, str]] | None = None,
) -> list[tuple[str, str]]:
    request_reference = exists().where(
        SupportAccessRequest.tenant_id == SupportAccessGrant.tenant_id,
        SupportAccessRequest.grant_id == SupportAccessGrant.id,
    )
    session_reference = exists().where(
        SupportSession.tenant_id == SupportAccessGrant.tenant_id,
        SupportSession.grant_id == SupportAccessGrant.id,
    )
    if ignored_request_keys:
        request_reference = exists().where(
            SupportAccessRequest.tenant_id == SupportAccessGrant.tenant_id,
            SupportAccessRequest.grant_id == SupportAccessGrant.id,
            tuple_(
                SupportAccessRequest.tenant_id,
                SupportAccessRequest.id,
            ).not_in(ignored_request_keys),
        )
    if ignored_session_keys:
        session_reference = exists().where(
            SupportSession.tenant_id == SupportAccessGrant.tenant_id,
            SupportSession.grant_id == SupportAccessGrant.id,
            tuple_(
                SupportSession.tenant_id,
                SupportSession.id,
            ).not_in(ignored_session_keys),
        )
    rows = session.execute(
        select(SupportAccessGrant.tenant_id, SupportAccessGrant.id)
        .where(
            or_(
                SupportAccessGrant.revoked_at < cutoff,
                (
                    SupportAccessGrant.revoked_at.is_(None)
                    & (SupportAccessGrant.expires_at < cutoff)
                ),
            ),
            ~request_reference,
            ~session_reference,
        )
        .order_by(
            SupportAccessGrant.revoked_at,
            SupportAccessGrant.expires_at,
            SupportAccessGrant.id,
        )
        .limit(batch_size)
    ).all()
    return [(row.tenant_id, row.id) for row in rows]
