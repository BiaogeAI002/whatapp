"""DEC05 cleanup for terminal M/P sessions and authentication challenges."""

from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select, tuple_

from app import db
from app.modules.identity.models import (
    AuthChallenge,
    AuthSession,
    PlatformSession,
    SupportSession,
)
from app.modules.retention.core import (
    add_bounded_rows,
    utc_naive,
    utc_now_naive,
    validate_cleanup_args,
)


def purge_identity_retention(
    *,
    retain_days: int = 30,
    batch_size: int = 1000,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Delete one bounded batch of terminal M/P sessions and auth challenges.

    Natural expiry uses ``expires_at``, revoked sessions use ``updated_at``,
    consumed challenges use ``consumed_at``, and locked challenges use
    ``updated_at``. Rows exactly on the cutoff remain.
    """
    validate_cleanup_args(retain_days=retain_days, batch_size=batch_size)
    cutoff = utc_naive(now) if now is not None else utc_now_naive()
    cutoff -= timedelta(days=retain_days)

    with db.session() as session:
        auth_keys: list[tuple[str, str]] = []
        _fill_auth_sessions(session, auth_keys, cutoff=cutoff, batch_size=batch_size)

        platform_ids: list[str] = []
        referenced = exists().where(
            SupportSession.platform_session_id == PlatformSession.id
        )
        expiry_rows = session.execute(
            select(PlatformSession.id)
            .where(
                PlatformSession.status.in_(("active", "expired")),
                PlatformSession.expires_at < cutoff,
                ~referenced,
            )
            .order_by(PlatformSession.expires_at, PlatformSession.id)
            .limit(batch_size)
        ).all()
        platform_ids.extend(row.id for row in expiry_rows)
        if len(platform_ids) < batch_size:
            revoked_rows = session.execute(
                select(PlatformSession.id)
                .where(
                    PlatformSession.status == "revoked",
                    PlatformSession.updated_at < cutoff,
                    ~referenced,
                )
                .order_by(PlatformSession.updated_at, PlatformSession.id)
                .limit(batch_size - len(platform_ids))
            ).all()
            platform_ids.extend(row.id for row in revoked_rows)

        challenge_ids: list[str] = []
        _fill_challenges(
            session,
            challenge_ids,
            cutoff=cutoff,
            batch_size=batch_size,
        )

        counts = {
            "auth_sessions": len(auth_keys),
            "platform_sessions": len(platform_ids),
            "auth_challenges": len(challenge_ids),
        }
        if dry_run:
            return counts

        if auth_keys:
            session.execute(
                delete(AuthSession).where(
                    tuple_(AuthSession.tenant_id, AuthSession.id).in_(auth_keys)
                )
            )
        if platform_ids:
            session.execute(
                delete(PlatformSession).where(PlatformSession.id.in_(platform_ids))
            )
        if challenge_ids:
            session.execute(
                delete(AuthChallenge).where(AuthChallenge.id.in_(challenge_ids))
            )
        session.commit()
        return counts


def _fill_auth_sessions(
    session,
    candidates: list[tuple[str, str]],
    *,
    cutoff: datetime,
    batch_size: int,
) -> None:
    expiry_rows = session.execute(
        select(AuthSession.tenant_id, AuthSession.id)
        .where(
            AuthSession.status.in_(("active", "expired")),
            AuthSession.expires_at < cutoff,
        )
        .order_by(AuthSession.expires_at, AuthSession.id)
        .limit(batch_size)
    ).all()
    add_bounded_rows(candidates, expiry_rows, remaining=batch_size)
    if len(candidates) >= batch_size:
        return
    revoked_rows = session.execute(
        select(AuthSession.tenant_id, AuthSession.id)
        .where(
            AuthSession.status == "revoked",
            AuthSession.updated_at < cutoff,
        )
        .order_by(AuthSession.updated_at, AuthSession.id)
        .limit(batch_size - len(candidates))
    ).all()
    add_bounded_rows(
        candidates,
        revoked_rows,
        remaining=batch_size - len(candidates),
    )


def _fill_challenges(
    session,
    candidates: list[str],
    *,
    cutoff: datetime,
    batch_size: int,
) -> None:
    consumed_rows = session.execute(
        select(AuthChallenge.id)
        .where(
            AuthChallenge.status == "consumed",
            AuthChallenge.consumed_at.is_not(None),
            AuthChallenge.consumed_at < cutoff,
        )
        .order_by(AuthChallenge.consumed_at, AuthChallenge.id)
        .limit(batch_size)
    ).all()
    candidates.extend(row.id for row in consumed_rows)
    if len(candidates) >= batch_size:
        return

    expired_rows = session.execute(
        select(AuthChallenge.id)
        .where(
            AuthChallenge.status.in_(("pending", "expired")),
            AuthChallenge.expires_at < cutoff,
        )
        .order_by(AuthChallenge.expires_at, AuthChallenge.id)
        .limit(batch_size - len(candidates))
    ).all()
    candidates.extend(row.id for row in expired_rows)
    if len(candidates) >= batch_size:
        return

    locked_rows = session.execute(
        select(AuthChallenge.id)
        .where(
            AuthChallenge.status == "locked",
            AuthChallenge.updated_at < cutoff,
        )
        .order_by(AuthChallenge.updated_at, AuthChallenge.id)
        .limit(batch_size - len(candidates))
    ).all()
    candidates.extend(row.id for row in locked_rows)
