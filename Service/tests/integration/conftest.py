"""Scoped helpers for HTTP idempotency-expiry regressions; no external calls."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, false, select
from sqlalchemy.orm import Session

from app.modules.developer.models import IdempotencyRecord


@pytest.fixture
def request_record(db_engine):
    def load(operation, key, tenant, member, *, expire=False):
        with Session(db_engine) as s:
            row = s.scalars(select(IdempotencyRecord).filter_by(
                tenant_id=tenant, actor_type="member", actor_id=member,
                operation=operation, key=key,
            )).one()
            if expire:
                row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
                s.commit()
            return row.resource_id, row.expires_at

    return load


@pytest.fixture
def force_collision_readback(db_engine):
    """Simulate only a first-read miss; let real MySQL adjudicate duplicate scope.

    The committed winner, failed INSERT, rollback and subsequent reads are real.
    Event handlers are active only during a single synthetic HTTP request.
    """
    from contextlib import contextmanager

    @contextmanager
    def installed(enabled):
        observed = {"reads": 0, "duplicate_scope": False}

        def first_miss(state):
            if not state.is_select or not any(
                c.get("entity") is IdempotencyRecord
                for c in getattr(state.statement, "column_descriptions", ())
            ):
                return
            observed["reads"] += 1
            if observed["reads"] == 1:
                state.statement = state.statement.where(false())

        def db_error(ctx):
            exc = ctx.original_exception
            if exc.args and exc.args[0] == 1062 and "uq_idempotency_records_scope" in str(exc):
                observed["duplicate_scope"] = True

        if not enabled:
            yield observed
            return
        # The application creates its own engine; listen to its class, not the fixture instance.
        event.listen(Session, "do_orm_execute", first_miss)
        event.listen(type(db_engine), "handle_error", db_error)
        try:
            yield observed
        finally:
            event.remove(type(db_engine), "handle_error", db_error)
            event.remove(Session, "do_orm_execute", first_miss)

    return installed


@pytest.fixture
def verify_retry():
    def check(first, retry, expected, *, collision=False, observed=None):
        old = first.json()["data"]["id"]
        body = retry.json()
        new = (body.get("data") or {}).get("id")
        error = body.get("error") or {}
        relation = "none" if not new else ("old" if new == old else "new")
        hash_conflict = (
            error.get("code") == "STATE_CONFLICT" and error.get("message") == "幂等键已用于不同请求"
        )
        print(f"HTTP first={first.status_code} retry={retry.status_code} resource={relation} "
              f"code={error.get('code')} hash_conflict={hash_conflict}")
        if collision:
            assert observed["duplicate_scope"] and observed["reads"] >= 2, observed
        assert retry.status_code == expected, (retry.status_code, expected, relation)
        if expected == 409:
            assert hash_conflict and not new
        else:
            assert new and (new == old) == (expected == 200)

    return check
