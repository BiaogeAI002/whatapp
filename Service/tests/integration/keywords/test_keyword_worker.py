"""T06-A2F bounded local keyword scans and worker recovery."""

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Message
from app.modules.identity.models import JobRun, MemberRole
from app.modules.keywords import service as keyword_service
from app.modules.keywords.models import (
    KeywordHit,
    KeywordScanRun,
)
from app.workers.keyword_worker import run_once

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, idempotency_key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _create_rule(
    client,
    actor: dict,
    *,
    phrase: str = "报价",
    key: str = "keyword-scan-rule-001",
) -> dict:
    response = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": phrase, "mode": "contains", "enabled": True},
        headers=_headers(actor["csrf"], idempotency_key=key),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_scan(
    client,
    actor: dict,
    *,
    from_at: datetime,
    to_at: datetime,
    mode: str = "range",
):
    return client.post(
        "/api/v1/keyword-scans",
        json={
            "mode": mode,
            "from_at": from_at.isoformat().replace("+00:00", "Z"),
            "to_at": to_at.isoformat().replace("+00:00", "Z"),
        },
        headers=_headers(actor["csrf"]),
    )


def _window(db_engine, tenant_id: str) -> tuple[datetime, datetime]:
    with Session(db_engine) as session:
        occurred = list(
            session.execute(
                select(Message.occurred_at)
                .where(Message.tenant_id == tenant_id)
                .order_by(Message.seq)
            ).scalars()
        )
    return occurred[0] - timedelta(minutes=1), occurred[-1] + timedelta(minutes=1)


def _scan_state(db_engine, tenant_id: str, scan_id: str) -> tuple[KeywordScanRun, JobRun]:
    with Session(db_engine) as session:
        scan = session.get(KeywordScanRun, (tenant_id, scan_id))
        job = session.execute(
            select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == scan.job_id)
        ).scalar_one()
    assert scan is not None
    return scan, job


def test_scan_api_enforces_24_hours_and_reuses_an_active_job(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])

    created = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    operator = keyword_setup["switch"](keyword_setup["actors"]["scan_operator"])
    replay = _create_scan(client, operator, from_at=from_at, to_at=to_at)
    too_wide = _create_scan(
        client,
        operator,
        from_at=to_at - timedelta(hours=24, seconds=1),
        to_at=to_at,
    )
    invalid = _create_scan(client, operator, from_at=to_at, to_at=from_at)

    assert created.status_code == 202, created.text
    assert replay.status_code == 202
    assert created.json()["data"]["id"] == replay.json()["data"]["id"]
    assert created.json()["data"]["status"] == "pending"
    assert too_wide.status_code == 400
    assert invalid.status_code == 422

    scan, _ = _scan_state(
        db_engine,
        keyword_setup["tenant"]["id"],
        created.json()["data"]["id"],
    )
    assert scan.mode == "range"
    assert len(scan.rule_versions) == 1


def test_worker_uses_snapshot_but_skips_rule_disabled_after_request(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    rule = _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    created = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    scan_id = created.json()["data"]["id"]

    updated = client.patch(
        f"/api/v1/keyword-rules/{rule['id']}",
        json={"phrase": "询价"},
        headers={
            **_headers(actor["csrf"]),
            "If-Match": f'"{rule["version"]}"',
        },
    )
    assert updated.status_code == 200
    assert run_once() is True

    scan, job = _scan_state(db_engine, keyword_setup["tenant"]["id"], scan_id)
    with Session(db_engine) as session:
        hits = list(
            session.execute(
                select(KeywordHit)
                .where(KeywordHit.tenant_id == keyword_setup["tenant"]["id"])
                .order_by(KeywordHit.hit_seq)
            ).scalars()
        )
    assert job.status == "succeeded"
    assert scan.last_success_watermark == scan.to_at
    assert [hit.rule_version for hit in hits] == [1, 1]

    second_rule = _create_rule(
        client,
        actor,
        phrase="不会出现",
        key="keyword-scan-rule-002",
    )
    disabled = client.delete(
        f"/api/v1/keyword-rules/{second_rule['id']}",
        headers={
            **_headers(actor["csrf"]),
            "If-Match": f'"{second_rule["version"]}"',
        },
    )
    assert disabled.status_code == 204
    monkeypatch.setattr(keyword_service, "now", lambda: to_at + timedelta(minutes=2))
    second = _create_scan(
        client,
        actor,
        from_at=from_at,
        to_at=to_at + timedelta(minutes=1),
        mode="gap_fill",
    )
    assert second.status_code == 202
    assert run_once() is True
    with Session(db_engine) as session:
        disabled_hit_count = session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == keyword_setup["tenant"]["id"],
                KeywordHit.rule_id == second_rule["id"],
            )
        ).scalar_one()
    assert disabled_hit_count == 0


def test_two_scans_and_worker_replays_never_duplicate_hits(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    first = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    assert run_once() is True
    second = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    assert first.json()["data"]["id"] != second.json()["data"]["id"]
    assert run_once() is True
    assert run_once() is False

    with Session(db_engine) as session:
        hit_count = session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == keyword_setup["tenant"]["id"]
            )
        ).scalar_one()
    assert hit_count == 2


def test_gap_fill_continues_from_latest_successful_watermark(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    first = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    assert first.status_code == 202
    assert run_once() is True

    server_now = to_at + timedelta(minutes=30)
    client_end = to_at + timedelta(minutes=5)
    monkeypatch.setattr(keyword_service, "now", lambda: server_now)
    gap = _create_scan(
        client,
        actor,
        from_at=from_at - timedelta(hours=1),
        to_at=client_end,
        mode="gap_fill",
    )

    assert gap.status_code == 202, gap.text
    assert datetime.fromisoformat(gap.json()["data"]["from_at"]) == to_at
    assert datetime.fromisoformat(gap.json()["data"]["to_at"]) == server_now


def test_gap_fill_ignores_successful_watermarks_after_server_now(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    _, message_window_end = _window(db_engine, keyword_setup["tenant"]["id"])
    future_from = message_window_end + timedelta(hours=2)
    future_to = future_from + timedelta(hours=1)
    future_scan = _create_scan(
        client,
        actor,
        from_at=future_from,
        to_at=future_to,
    )
    assert future_scan.status_code == 202
    assert run_once() is True

    server_now = message_window_end + timedelta(hours=1)
    requested_from = message_window_end
    monkeypatch.setattr(keyword_service, "now", lambda: server_now)
    gap = _create_scan(
        client,
        actor,
        from_at=requested_from,
        to_at=server_now,
        mode="gap_fill",
    )

    assert gap.status_code == 202, gap.text
    assert datetime.fromisoformat(gap.json()["data"]["from_at"]) == requested_from
    assert datetime.fromisoformat(gap.json()["data"]["to_at"]) == server_now


def test_gap_fill_splits_backlog_into_consecutive_24_hour_windows(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    first = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    assert first.status_code == 202
    assert run_once() is True

    server_now = to_at + timedelta(hours=49)
    monkeypatch.setattr(keyword_service, "now", lambda: server_now)
    expected_windows = (
        (to_at, to_at + timedelta(hours=24)),
        (to_at + timedelta(hours=24), to_at + timedelta(hours=48)),
        (to_at + timedelta(hours=48), server_now),
    )

    for index, (expected_from, expected_to) in enumerate(expected_windows):
        gap = _create_scan(
            client,
            actor,
            from_at=from_at - timedelta(hours=1),
            to_at=to_at + timedelta(minutes=index + 1),
            mode="gap_fill",
        )
        assert gap.status_code == 202, gap.text
        assert datetime.fromisoformat(gap.json()["data"]["from_at"]) == expected_from
        assert datetime.fromisoformat(gap.json()["data"]["to_at"]) == expected_to
        assert run_once() is True


def test_worker_reads_scan_messages_in_bounded_keyset_batches(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    created = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    assert created.status_code == 202
    monkeypatch.setattr(keyword_service, "_SCAN_MESSAGE_BATCH_SIZE", 1, raising=False)

    real_batch = keyword_service._keyword_scan_message_batch
    batch_sizes: list[int] = []

    def capture_batch(*args, **kwargs):
        batch = real_batch(*args, **kwargs)
        batch_sizes.append(len(batch))
        return batch

    monkeypatch.setattr(keyword_service, "_keyword_scan_message_batch", capture_batch)
    assert run_once() is True

    _, job = _scan_state(
        db_engine,
        keyword_setup["tenant"]["id"],
        created.json()["data"]["id"],
    )
    assert job.processed == 2
    assert batch_sizes == [1, 1, 0]


def test_stale_worker_claim_stops_before_writing_new_hits(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    _create_scan(client, actor, from_at=from_at, to_at=to_at)
    stale_claim = keyword_service._claim_keyword_scan()
    assert stale_claim is not None
    tenant_id = keyword_setup["tenant"]["id"]
    job_id = stale_claim[1]
    with Session(db_engine) as session:
        job = session.get(JobRun, (tenant_id, job_id))
        assert job is not None
        job.lease_generation += 1
        job.lease_until = datetime.now() + timedelta(minutes=5)
        session.commit()

    monkeypatch.setattr(keyword_service, "_claim_keyword_scan", lambda: stale_claim)
    assert keyword_service.process_next_keyword_scan() is True

    with Session(db_engine) as session:
        hit_count = session.execute(
            select(func.count(KeywordHit.id)).where(KeywordHit.tenant_id == tenant_id)
        ).scalar_one()
    assert hit_count == 0


def test_failed_scan_keeps_watermark_unchanged(
    client,
    db_engine,
    keyword_setup,
    monkeypatch,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    created = _create_scan(client, actor, from_at=from_at, to_at=to_at)

    def fail_scan(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("synthetic failure contains no message body")

    monkeypatch.setattr(keyword_service, "_record_snapshot_hits", fail_scan)
    assert run_once() is True

    scan, job = _scan_state(
        db_engine,
        keyword_setup["tenant"]["id"],
        created.json()["data"]["id"],
    )
    assert job.status == "failed"
    assert job.error_code == "keyword_scan_failed"
    assert scan.last_success_watermark is None


def test_worker_fails_scan_when_requester_permission_is_revoked(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    created = _create_scan(client, actor, from_at=from_at, to_at=to_at)
    with db_engine.begin() as connection:
        connection.execute(
            delete(MemberRole).where(
                MemberRole.tenant_id == keyword_setup["tenant"]["id"],
                MemberRole.membership_id == actor["member_id"],
            )
        )

    assert run_once() is True
    scan, job = _scan_state(
        db_engine,
        keyword_setup["tenant"]["id"],
        created.json()["data"]["id"],
    )
    assert job.status == "failed"
    assert job.error_code == "keyword_scan_permission_revoked"
    assert scan.last_success_watermark is None
    with Session(db_engine) as session:
        assert (
            session.execute(
                select(func.count(KeywordHit.id)).where(
                    KeywordHit.tenant_id == keyword_setup["tenant"]["id"]
                )
            ).scalar_one()
            == 0
        )


def test_scan_read_is_tenant_scoped(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    _create_rule(client, actor)
    from_at, to_at = _window(db_engine, keyword_setup["tenant"]["id"])
    created = _create_scan(client, actor, from_at=from_at, to_at=to_at)

    own = client.get(
        f"/api/v1/keyword-scans/{created.json()['data']['id']}",
        headers=ORIGIN,
    )
    keyword_setup["switch"](keyword_setup["actors"]["other_tenant"])
    other = client.get(
        f"/api/v1/keyword-scans/{created.json()['data']['id']}",
        headers=ORIGIN,
    )

    assert own.status_code == 200
    assert other.status_code == 404
