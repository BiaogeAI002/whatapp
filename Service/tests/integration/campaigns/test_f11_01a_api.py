"""F11.01-A template and campaign API behavior."""

import hashlib
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.campaigns import cursor as campaign_cursor
from app.modules.campaigns import validation as campaign_validation_service
from app.modules.campaigns.models import Campaign, CampaignRecipient, CampaignValidation
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import JobRun
from app.modules.message_templates import service as message_template_service
from app.workers import status as worker_status

ORIGIN = {"Origin": "http://testserver"}

# E5b：第二个请求里幂等表的事件序列（insert 尝试含失败、1062 只认 scope 唯一键）。
EXPECTED_EVENTS = {
    (False, False): [],
    (True, False): ["delete", "insert"],
    (False, True): ["insert", "1062"],
    (True, True): ["insert", "1062", "delete", "insert"],
}


def _headers(actor: dict, *, key: str | None = None, version: int | None = None):
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        headers["Idempotency-Key"] = key
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create_campaign(client, actor: dict, setup: dict, **overrides):
    payload = {
        "name": "Spring campaign",
        "connection_id": setup["connection_id"],
        "message_template_id": setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip", "lead"]},
    }
    payload.update(overrides)
    return client.post(
        "/api/v1/campaigns",
        json=payload,
        headers=_headers(
            actor,
            key=f"campaign-create-{uuid.uuid4()}",
        ),
    )


def _assert_job_replay(first, replay, record_property):
    record_property("first_http", first.status_code)
    record_property("replay_http", replay.status_code)
    assert (first.status_code, replay.status_code) == (202, 200)
    job_id = first.json()["data"]["id"]
    same_job = bool(job_id) and replay.json()["data"]["id"] == job_id
    record_property("same_nonempty_job", same_job)
    assert same_job


def test_template_read_and_sync_are_tenant_scoped(client, campaign_setup, record_property):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    listed = client.get(
        f"/api/v1/message-templates?connection_id={campaign_setup['connection_id']}",
        headers=ORIGIN,
    )
    assert listed.status_code == 200
    assert {row["approval"] for row in listed.json()["data"]} == {"approved", "rejected"}

    first = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(editor, key="message-template-sync-key"),
    )
    replay = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(editor, key="message-template-sync-key"),
    )
    _assert_job_replay(first, replay, record_property)
    data = first.json()["data"]
    assert data["kind"] == "message_template_sync"
    assert data["status"] == "failed"
    assert data["error_code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    assert data["resource"]["url"] == (
        f"/api/v1/connections/{campaign_setup['connection_id']}"
    )

    no_csrf = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers={**ORIGIN, "Idempotency-Key": "message-sync-no-csrf"},
    )
    assert no_csrf.status_code == 403

    reader = campaign_setup["switch"](campaign_setup["reader"])
    denied = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(reader, key="reader-template-sync-key"),
    )
    assert denied.status_code == 403


def test_template_sync_expired_idempotency_key_creates_new_job(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    key = "message-template-sync-expired-key"
    payload = {"connection_id": campaign_setup["connection_id"]}
    first = client.post(
        "/api/v1/message-templates/sync",
        json=payload,
        headers=_headers(editor, key=key),
    )
    assert first.status_code == 202, first.text
    first_job_id = first.json()["data"]["id"]
    _set_idempotency_expiry(
        db_engine,
        campaign_setup["tenant"]["id"],
        "message_template.sync",
        key,
        seconds_from_now=-1,
    )

    replay = client.post(
        "/api/v1/message-templates/sync",
        json=payload,
        headers=_headers(editor, key=key),
    )
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] != first_job_id

@pytest.mark.parametrize(
    ("changed", "expired", "collision"),
    [
        pytest.param(False, False, False, id="live-same-lookup"),
        pytest.param(True, False, False, id="live-changed-lookup"),
        pytest.param(False, True, False, id="expired-same-lookup"),
        pytest.param(True, True, False, id="expired-changed-lookup"),
        pytest.param(False, False, True, id="live-same-readback"),
        pytest.param(True, False, True, id="live-changed-readback"),
        # E5b：过期记录在冲突回读里被删除后只重试一次创建，期望 202（原先返回 409）。
        pytest.param(False, True, True, id="expired-same-readback"),
        pytest.param(True, True, True, id="expired-changed-readback"),
    ],
)
def test_template_sync_request_expiry(
    client, campaign_setup, request_record, verify_retry, force_collision_readback,
    count_idempotency_events, changed, expired, collision,
):
    actor = campaign_setup["switch"](campaign_setup["editor"])
    key = "expiry-sync-" + uuid.uuid4().hex

    def send(connection):
        return client.post(
            "/api/v1/message-templates/sync", json={"connection_id": connection},
            headers=_headers(actor, key=key),
        )

    first = send(campaign_setup["connection_id"])
    assert first.status_code == 202
    scope = ("message_template.sync", key, actor["tenant_id"], actor["id"])
    assert request_record(*scope, expire=expired)[0] == first.json()["data"]["id"]
    with count_idempotency_events() as events, force_collision_readback(
        collision
    ) as observed:
        retry = send(campaign_setup["second_connection_id" if changed else "connection_id"])
    assert events == EXPECTED_EVENTS[(expired, collision)], events
    verify_retry(first, retry, 202 if expired else (409 if changed else 200),
                 collision=collision, observed=observed)
    if expired:
        assert request_record(*scope)[0] == retry.json()["data"]["id"]


def test_template_sync_gives_up_after_one_retry(
    client, campaign_setup, request_record, force_collision_readback,
    count_idempotency_events,
):
    """预算耗尽：两次尝试仍拿不到可回放赢家时，不造 409、也不发第三次。"""

    actor = campaign_setup["switch"](campaign_setup["editor"])
    key = "expiry-sync-budget-" + uuid.uuid4().hex
    first = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": campaign_setup["connection_id"]},
        headers=_headers(actor, key=key),
    )
    assert first.status_code == 202
    scope = ("message_template.sync", key, actor["tenant_id"], actor["id"])
    original = request_record(*scope)[0]

    # 让前四次幂等 SELECT 都读空：两次尝试都会撞唯一键、两次回读也看不到赢家。
    # 预算耗尽后不造 409，异常交回既有 5xx 处理；测试客户端默认会把它抛出来。
    with count_idempotency_events() as events, force_collision_readback(True, misses=4):
        with pytest.raises(IntegrityError):
            client.post(
                "/api/v1/message-templates/sync",
                json={"connection_id": campaign_setup["second_connection_id"]},
                headers=_headers(actor, key=key),
            )

    assert events.count("insert") == 2, events
    assert events.count("1062") == 2, events
    assert events.count("delete") == 0, events
    # 首次请求的记录没被误删，仍是同一个资源。
    assert request_record(*scope)[0] == original


@pytest.mark.parametrize("changed", [False, True], ids=["same", "changed"])
@pytest.mark.parametrize("expired", [False, True], ids=["live", "expired"])

def test_campaign_validate_request_expiry(
    client, campaign_setup, db_engine, request_record, verify_retry, changed, expired,
):
    actor = campaign_setup["switch"](campaign_setup["editor"])
    key = "expiry-campaign-" + uuid.uuid4().hex
    created = _create_campaign(client, actor, campaign_setup)
    assert created.status_code == 201
    campaign = created.json()["data"]

    def send(c):
        return client.post(f"/api/v1/campaigns/{c['id']}/validate",
                           headers=_headers(actor, key=key, version=c["version"]))

    before = datetime.now(UTC).replace(tzinfo=None)
    first = send(campaign)
    after = datetime.now(UTC).replace(tzinfo=None)
    assert first.status_code == 202
    old = first.json()["data"]["id"]
    scope = ("campaign.validate", key, actor["tenant_id"], actor["id"])
    resource, request_end = request_record(*scope)
    assert resource == old
    assert before <= request_end - timedelta(hours=24) <= after
    with Session(db_engine) as s:
        result = s.scalars(select(CampaignValidation).filter_by(
            tenant_id=actor["tenant_id"], campaign_id=campaign["id"], job_id=old,
        )).one()
        assert before <= result.expires_at - timedelta(minutes=15) <= after
    assert process_next_campaign_validation()
    detail = client.get(f"/api/v1/campaigns/{campaign['id']}")
    assert detail.status_code == 200
    ready = detail.json()["data"]
    assert ready["status"] == "draft" and ready["version"] == campaign["version"]
    if changed:
        other = _create_campaign(client, actor, campaign_setup, name="Second synthetic draft")
        assert other.status_code == 201
        ready = other.json()["data"]
    if expired:
        request_record(*scope, expire=True)
    retry = send(ready)
    verify_retry(first, retry, 202 if expired else (409 if changed else 200))
    if expired:
        assert request_record(*scope)[0] == retry.json()["data"]["id"]


def test_template_detail_is_readable_in_tenant_and_hidden_across_tenants(
    client,
    campaign_setup,
):
    campaign_setup["switch"](campaign_setup["reader"])
    detail = client.get(
        f"/api/v1/message-templates/{campaign_setup['approved_template']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.headers["ETag"] == '"1"'
    assert detail.json()["data"]["approval"] == "approved"

    campaign_setup["switch"](campaign_setup["other_editor"])
    hidden = client.get(
        f"/api/v1/message-templates/{campaign_setup['approved_template']}",
        headers=ORIGIN,
    )
    assert hidden.status_code == 404


def test_template_list_rejects_unknown_approval(client, campaign_setup):
    campaign_setup["switch"](campaign_setup["editor"])
    response = client.get(
        "/api/v1/message-templates?approval=unknown",
        headers=ORIGIN,
    )
    assert response.status_code == 422


def test_concurrent_sync_same_key_different_connections_returns_conflict(
    client,
    campaign_setup,
    db_engine,
    monkeypatch,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    barrier = Barrier(2)
    original_capability_check = message_template_service._unsupported_capability

    def synchronize_after_existing_lookup(capabilities):
        barrier.wait(timeout=10)
        return original_capability_check(capabilities)

    monkeypatch.setattr(
        message_template_service,
        "_unsupported_capability",
        synchronize_after_existing_lookup,
    )
    headers = _headers(editor, key="message-template-concurrent-key")

    def sync(connection_id: str):
        return client.post(
            "/api/v1/message-templates/sync",
            json={"connection_id": connection_id},
            headers=headers,
        )

    connection_ids = (
        campaign_setup["connection_id"],
        campaign_setup["second_connection_id"],
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(sync, connection_ids))

    assert sorted(response.status_code for response in responses) == [202, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["error"]["code"] == "STATE_CONFLICT"
    with db_engine.connect() as connection:
        job_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND kind='message_template_sync'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
        idempotency_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='message_template.sync'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
    assert job_count == 1
    assert idempotency_count == 1


def test_concurrent_campaign_create_same_key_returns_same_campaign(
    client,
    campaign_setup,
    db_engine,
    monkeypatch,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    barrier = Barrier(2)
    original_flush = Session.flush

    def synchronize_before_campaign_insert(session):
        if any(isinstance(item, Campaign) for item in session.new):
            barrier.wait(timeout=10)
        return original_flush(session)

    monkeypatch.setattr(
        Session,
        "flush",
        synchronize_before_campaign_insert,
    )
    payload = {
        "name": "Concurrent campaign",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    headers = _headers(editor, key="campaign-concurrent-create-key")

    def create():
        return client.post("/api/v1/campaigns", json=payload, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: create(), range(2)))

    assert sorted(response.status_code for response in responses) == [200, 201]
    campaign_ids = {response.json()["data"]["id"] for response in responses}
    assert len(campaign_ids) == 1
    with db_engine.connect() as connection:
        campaign_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND name='Concurrent campaign'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
        idempotency_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='campaign.create' "
                "AND `key`='campaign-concurrent-create-key'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
    assert campaign_count == 1
    assert idempotency_count == 1


def test_campaign_hash_uses_canonical_audience_on_create_and_patch(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = _create_campaign(
        client,
        editor,
        campaign_setup,
        recipient_filter={"tags": [" vip ", "lead", "vip"]},
    )
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]
    assert campaign["recipient_filter"] == {"tags": ["lead", "vip"]}
    canonical_create = json.dumps(
        {
            "name": campaign["name"],
            "connection_id": campaign["connection_id"],
            "message_template_id": campaign["message_template_id"],
            "locale": campaign["locale"],
            "variable_bindings": campaign["variable_bindings"],
            "recipient_filter": campaign["recipient_filter"],
            "content_preset_id": None,
            "content_preset_version": None,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    assert campaign["config_hash"] == hashlib.sha256(
        canonical_create.encode()
    ).hexdigest()

    patched = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"recipient_filter": {"tags": [" lead ", "vip", "lead"]}},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert patched.status_code == 200, patched.text
    changed = patched.json()["data"]
    assert changed["recipient_filter"] == {"tags": ["lead", "vip"]}
    canonical_patch = json.dumps(
        {
            "name": changed["name"],
            "connection_id": changed["connection_id"],
            "message_template_id": changed["message_template_id"],
            "locale": changed["locale"],
            "variable_bindings": changed["variable_bindings"],
            "recipient_filter": changed["recipient_filter"],
            "content_preset_id": None,
            "content_preset_version": None,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    assert changed["config_hash"] == hashlib.sha256(
        canonical_patch.encode()
    ).hexdigest()


def test_campaign_create_reordered_audience_replays_same_idempotent_campaign(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    payload = {
        "name": "Canonical replay",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
    }
    headers = _headers(editor, key="campaign-canonical-replay-key")
    first = client.post(
        "/api/v1/campaigns",
        json={**payload, "recipient_filter": {"tags": ["vip", "lead"]}},
        headers=headers,
    )
    replay = client.post(
        "/api/v1/campaigns",
        json={**payload, "recipient_filter": {"tags": ["lead", "vip"]}},
        headers=headers,
    )

    assert first.status_code == 201, first.text
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
    assert replay.json()["data"]["config_hash"] == first.json()["data"]["config_hash"]


def test_campaign_create_propagates_unrelated_integrity_errors(
    client,
    campaign_setup,
    monkeypatch,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    original_commit = Session.commit

    def fail_unrelated_integrity(session):
        if any(
            isinstance(item, IdempotencyRecord)
            and item.operation == "campaign.create"
            for item in session.new
        ):
            raise IntegrityError(
                "INSERT campaigns",
                {},
                Exception("foreign key constraint failed"),
            )
        return original_commit(session)

    monkeypatch.setattr(Session, "commit", fail_unrelated_integrity)
    with pytest.raises(IntegrityError):
        client.post(
            "/api/v1/campaigns",
            json={
                "name": "Broken integrity",
                "connection_id": campaign_setup["connection_id"],
                "message_template_id": campaign_setup["approved_template"],
                "locale": "zh-CN",
                "variable_bindings": {
                    "first_name": {
                        "source": "recipient.display_name",
                        "fallback": "customer",
                    }
                },
                "recipient_filter": {"tags": ["vip"]},
            },
            headers=_headers(editor, key="campaign-unrelated-integrity-key"),
        )


def test_campaign_validation_uses_tag_union_and_replaces_recipient_facts(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = _create_campaign(client, editor, campaign_setup)
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]

    first = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-validate-first",
            version=campaign["version"],
        ),
    )
    assert first.status_code == 202, first.text
    pending_url = first.json()["data"]["result_resource"]["url"]
    assert client.get(pending_url, headers=ORIGIN).status_code == 409
    assert process_next_campaign_validation() is True
    job = client.get(first.json()["data"]["status_url"], headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded"
    assert job["failed"] == 0
    assert job["result_resource"]["type"] == "campaign_validation"
    assert job["result_resource"]["url"].startswith(
        f"/api/v1/campaigns/{campaign['id']}/validations/"
    )

    result = client.get(job["result_resource"]["url"], headers=ORIGIN)
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "private, no-store"
    data = result.json()["data"]
    assert data["eligible_count"] == 3
    assert data["suppressed_count"] == 1
    assert {
        error["code"] for error in data["errors"]
    } == {"CONSENT_MISSING"}
    consent_error = next(
        error for error in data["errors"] if error["code"] == "CONSENT_MISSING"
    )
    assert consent_error["contact_id"] == campaign_setup["contacts"]["no_consent"]["id"]
    assert consent_error["variables"] == []
    assert data["validation_token"]
    with db_engine.connect() as connection:
        side_effects = connection.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM messages) AS messages, "
                "(SELECT COUNT(*) FROM delivery_attempts) AS delivery_attempts, "
                "(SELECT COUNT(*) FROM quota_reservations) AS quota_reservations, "
                "(SELECT COUNT(*) FROM job_runs "
                " WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                " AND kind IN ('message_delivery','message_template_sync')) "
                " AS provider_jobs"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).mappings().one()
        assert dict(side_effects) == {
            "messages": 0,
            "delivery_attempts": 0,
            "quota_reservations": 0,
            "provider_jobs": 0,
        }
        token_hash = connection.execute(
            text(
                "SELECT validation_token_hash FROM campaign_validations "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": campaign_setup["tenant"]["id"],
                "id": job["result_resource"]["id"],
            },
        ).scalar_one()
    assert len(token_hash) == 64
    assert token_hash != data["validation_token"]

    campaign_setup["switch"](campaign_setup["other_editor"])
    assert client.get(job["result_resource"]["url"], headers=ORIGIN).status_code == 404
    editor = campaign_setup["switch"](campaign_setup["editor"])

    campaign_now = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=ORIGIN)
    assert campaign_now.json()["data"]["status"] == "draft"
    second = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-validate-second",
            version=campaign_now.json()["data"]["version"],
        ),
    )
    assert second.status_code == 202
    assert process_next_campaign_validation() is True
    with Session(db_engine) as session:
        rows = list(
            session.execute(
                select(CampaignRecipient).where(
                    CampaignRecipient.tenant_id == campaign_setup["tenant"]["id"],
                    CampaignRecipient.campaign_id == campaign["id"],
                )
            ).scalars()
        )
    assert len(rows) == 5
    rows_by_contact = {row.contact_id: row for row in rows}
    assert rows_by_contact[
        campaign_setup["contacts"]["no_consent"]["id"]
    ].eligibility == "pending"
    assert rows_by_contact[
        campaign_setup["contacts"]["no_consent"]["id"]
    ].reason_code == "consent_missing"
    assert rows_by_contact[
        campaign_setup["contacts"]["blocked"]["id"]
    ].eligibility == "suppressed"


def test_campaign_validate_expired_idempotency_key_creates_new_job(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    key = "campaign-validate-expired-key"
    first = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(editor, key=key, version=campaign["version"]),
    )
    assert first.status_code == 202, first.text
    first_job_id = first.json()["data"]["id"]
    assert process_next_campaign_validation() is True
    ready = client.get(
        f"/api/v1/campaigns/{campaign['id']}",
        headers=ORIGIN,
    ).json()["data"]
    assert ready["status"] == "draft"

    _set_idempotency_expiry(
        db_engine,
        campaign_setup["tenant"]["id"],
        "campaign.validate",
        key,
        seconds_from_now=-1,
    )

    replay = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(editor, key=key, version=ready["version"]),
    )
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] != first_job_id


def test_campaign_validation_warns_after_half_lease(
    client,
    campaign_setup,
    monkeypatch,
    caplog,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-half-lease",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202, queued.text

    ticks = {"count": 0}

    def fake_monotonic() -> float:
        ticks["count"] += 1
        return 0.0 if ticks["count"] == 1 else 31.0

    monkeypatch.setattr(campaign_validation_service, "monotonic", fake_monotonic)
    with caplog.at_level("WARNING", logger="app.modules.campaigns.validation"):
        assert process_next_campaign_validation() is True

    warnings = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "campaign_validation_slow"
    ]
    assert len(warnings) == 1
    assert warnings[0].job_id == queued.json()["data"]["id"]


def _claim_job(client, actor, campaign, *, key):
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(actor, key=key, version=campaign["version"]),
    )
    assert queued.status_code == 202, queued.text
    return queued.json()["data"]["id"]


def _job_row(db_engine, job_id: str):
    with db_engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT status, lease_until, lease_generation FROM job_runs "
                "WHERE id = UNHEX(REPLACE(:id, '-', ''))"
            ),
            {"id": job_id},
        ).mappings().one()


def test_campaign_validation_renews_its_lease_during_a_long_run(
    client,
    campaign_setup,
    monkeypatch,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    job_id = _claim_job(
        client, editor, campaign, key="campaign-lease-renewal"
    )

    claimed = campaign_validation_service._claim_next_validation()
    assert claimed is not None
    tenant_id, claimed_job_id, campaign_id, _, generation = claimed
    assert claimed_job_id == job_id

    # 续期是 CAS：generation 不符时抛 `_LeaseLost`，且不许改别人租约。
    lease_before_wrong_cas = _job_row(db_engine, job_id)["lease_until"]
    with pytest.raises(campaign_validation_service._LeaseLost) as lost:
        campaign_validation_service._renew_lease(
            tenant_id=tenant_id,
            job_id=job_id,
            generation=generation + 1,
            campaign_id=campaign_id,
        )
    assert lost.value.stage == "renewal"
    assert _job_row(db_engine, job_id)["lease_until"] == lease_before_wrong_cas

    # 模拟「长校验已经跑过一个租约」：租约过期，但 worker 其实还在干活。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until = UTC_TIMESTAMP(6) - INTERVAL 5 SECOND "
                "WHERE id = UNHEX(REPLACE(:id, '-', ''))"
            ),
            {"id": job_id},
        )
    stale_lease = _job_row(db_engine, job_id)["lease_until"]
    before = worker_status.collect_status("campaign_worker", "campaign_validate")
    assert before["expired_leases"] == 1
    assert worker_status.status_exit_code(before) == 1

    real_value_for_contact = campaign_validation_service._value_for_contact
    observed: dict[str, object] = {}

    def observing_value_for_contact(contact, *, source, source_row):
        if "during" not in observed:
            observed["during"] = worker_status.collect_status(
                "campaign_worker", "campaign_validate"
            )
            observed["lease_until"] = _job_row(db_engine, job_id)["lease_until"]
        return real_value_for_contact(
            contact, source=source, source_row=source_row
        )

    monkeypatch.setattr(
        campaign_validation_service,
        "_value_for_contact",
        observing_value_for_contact,
    )
    # 强制首个收件人前就续期一次，不必真等 20s。
    monkeypatch.setattr(campaign_validation_service, "_LEASE_RENEW_SECONDS", 0.0)

    assert campaign_validation_service._process_claimed_validation(claimed) is True

    during = observed["during"]
    assert during["db_ok"] is True
    assert during["expired_leases"] == 0
    # 健康 worker 跑长作业期间 --status 不再判降级。
    assert worker_status.status_exit_code(during) == 0
    assert observed["lease_until"] > stale_lease

    finished = _job_row(db_engine, job_id)
    assert finished["status"] == "succeeded"
    assert finished["lease_until"] is None
    after = worker_status.collect_status("campaign_worker", "campaign_validate")
    assert worker_status.status_exit_code(after) == 0


def _campaign_state(db_engine, tenant_id: str, campaign_id: str, job_id: str) -> dict:
    with db_engine.connect() as connection:
        campaign_status = connection.execute(
            text(
                "SELECT status FROM campaigns "
                "WHERE tenant_id = UNHEX(REPLACE(:tenant, '-', '')) "
                "AND id = UNHEX(REPLACE(:id, '-', ''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        ).scalar_one()
        recipients = connection.execute(
            text(
                "SELECT COUNT(*) FROM campaign_recipients "
                "WHERE tenant_id = UNHEX(REPLACE(:tenant, '-', '')) "
                "AND campaign_id = UNHEX(REPLACE(:id, '-', ''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        ).scalar_one()
        validation_hash = connection.execute(
            text(
                "SELECT validation_token_hash FROM campaign_validations "
                "WHERE tenant_id = UNHEX(REPLACE(:tenant, '-', '')) "
                "AND job_id = UNHEX(REPLACE(:id, '-', ''))"
            ),
            {"tenant": tenant_id, "id": job_id},
        ).scalar_one()
    return {
        "campaign_status": campaign_status,
        "recipients": int(recipients),
        "validation_token_hash": validation_hash,
    }


def test_lost_lease_aborts_without_writing_a_terminal_state(
    client,
    campaign_setup,
    monkeypatch,
    db_engine,
    caplog,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    job_id = _claim_job(client, editor, campaign, key="campaign-lost-lease")
    claimed = campaign_validation_service._claim_next_validation()
    assert claimed is not None
    tenant_id, _, campaign_id, _, generation = claimed
    real_renew = campaign_validation_service._renew_lease

    def taken_over_then_renew(**kwargs):
        # 模拟 GET_LOCK 失效：另一个进程在本次运行中途领走作业（generation +1）。
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE job_runs "
                    "SET lease_generation = lease_generation + 1, "
                    "lease_until = UTC_TIMESTAMP(6) + INTERVAL 60 SECOND "
                    "WHERE id = UNHEX(REPLACE(:id, '-', ''))"
                ),
                {"id": job_id},
            )
        # 下一次续期用旧 generation 做 CAS 必然不中：`_LeaseLost`。
        return real_renew(**kwargs)

    monkeypatch.setattr(
        campaign_validation_service, "_renew_lease", taken_over_then_renew
    )
    monkeypatch.setattr(campaign_validation_service, "_LEASE_RENEW_SECONDS", 0.0)

    with caplog.at_level("WARNING", logger="app.modules.campaigns.validation"):
        assert (
            campaign_validation_service._process_claimed_validation(claimed) is False
        )

    # 不写终态：作业保持赢家的 running + 新 generation，物化行与结果整体回滚。
    row = _job_row(db_engine, job_id)
    assert row["status"] == "running"
    assert row["lease_until"] is not None
    assert row["lease_generation"] == generation + 1
    state = _campaign_state(db_engine, tenant_id, campaign_id, job_id)
    assert state["campaign_status"] == "validating"
    assert state["recipients"] == 0
    assert state["validation_token_hash"] is None

    lost = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_lease_lost"
    ]
    assert len(lost) == 1
    assert lost[0].lease_stage == "renewal"
    assert lost[0].lease_generation == generation


def test_terminal_write_refuses_when_the_job_was_taken_over(
    client,
    campaign_setup,
    monkeypatch,
    db_engine,
    caplog,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    job_id = _claim_job(client, editor, campaign, key="campaign-taken-over")
    claimed = campaign_validation_service._claim_next_validation()
    assert claimed is not None
    tenant_id, _, campaign_id, _, generation = claimed

    real_value_for_contact = campaign_validation_service._value_for_contact
    taken: list[int] = []

    def takeover_value_for_contact(contact, *, source, source_row):
        if not taken:
            # 模拟 GET_LOCK 失效：处理中途作业被另一个进程领走（generation +1）。
            with db_engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE job_runs "
                        "SET lease_generation = lease_generation + 1, "
                        "lease_until = UTC_TIMESTAMP(6) + INTERVAL 60 SECOND "
                        "WHERE id = UNHEX(REPLACE(:id, '-', ''))"
                    ),
                    {"id": job_id},
                )
            taken.append(1)
        return real_value_for_contact(
            contact, source=source, source_row=source_row
        )

    monkeypatch.setattr(
        campaign_validation_service, "_value_for_contact", takeover_value_for_contact
    )
    # 隔离终态复检：续期假装一直成功，只看终态写能不能发现 generation 变了。
    monkeypatch.setattr(
        campaign_validation_service, "_renew_lease", lambda **kwargs: True
    )
    monkeypatch.setattr(campaign_validation_service, "_LEASE_RENEW_SECONDS", 0.0)

    with caplog.at_level("WARNING", logger="app.modules.campaigns.validation"):
        assert (
            campaign_validation_service._process_claimed_validation(claimed) is False
        )

    row = _job_row(db_engine, job_id)
    # 赢家的 running/G2 状态不许被旧持有者覆盖成 succeeded。
    assert row["status"] == "running"
    assert row["lease_generation"] == generation + 1
    state = _campaign_state(db_engine, tenant_id, campaign_id, job_id)
    assert state["campaign_status"] == "validating"
    assert state["recipients"] == 0
    lost = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_lease_lost"
    ]
    assert len(lost) == 1
    assert lost[0].lease_stage == "terminal"


def test_transient_lease_renewal_failure_is_retried_not_aborted(
    client,
    campaign_setup,
    monkeypatch,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    job_id = _claim_job(client, editor, campaign, key="campaign-renewal-transient")
    claimed = campaign_validation_service._claim_next_validation()
    assert claimed is not None

    real_renew = campaign_validation_service._renew_lease
    calls = {"count": 0}

    def flaky_renewal(**kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            # 瞬时 DB 错误：`_renew_lease` 已记 worker_lease_renewal_failed，返回 False。
            return False
        return real_renew(**kwargs)

    monkeypatch.setattr(campaign_validation_service, "_renew_lease", flaky_renewal)
    monkeypatch.setattr(campaign_validation_service, "_LEASE_RENEW_SECONDS", 0.0)

    assert campaign_validation_service._process_claimed_validation(claimed) is True

    row = _job_row(db_engine, job_id)
    assert row["status"] == "succeeded"
    # 第一次失手不中止，后续续期成功后才写字。
    assert calls["count"] >= 2


def _run_campaign_validation(client, actor, campaign, key):
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(actor, key=key, version=campaign["version"]),
    )
    assert queued.status_code == 202, queued.text
    assert process_next_campaign_validation() is True
    return client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]


def test_recipient_previews_are_masked_and_pinned_to_validation(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(
        client,
        editor,
        campaign_setup,
        recipient_filter={
            "contact_ids": [
                campaign_setup["contacts"][key]["id"]
                for key in ("alice", "blocked", "missing", "no_consent")
            ],
        },
        variable_bindings={
            "first_name": {
                "source": "recipient.variables.first_name",
            }
        },
    ).json()["data"]
    job = _run_campaign_validation(
        client,
        editor,
        campaign,
        "recipient-preview-validation",
    )
    assert job["status"] == "succeeded"

    with db_engine.connect() as connection:
        before = connection.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM messages) AS messages, "
                "(SELECT COUNT(*) FROM delivery_attempts) AS delivery_attempts, "
                "(SELECT COUNT(*) FROM quota_reservations) AS quota_reservations, "
                "(SELECT COUNT(*) FROM job_runs "
                " WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                " AND kind IN ('message_delivery','message_template_sync')) "
                " AS provider_jobs"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).mappings().one()

    response = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews?limit=100",
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    rows = response.json()["data"]
    assert len(rows) == 4
    assert all("phone" not in row for row in rows)
    assert all(row["phone_masked"].startswith("+") for row in rows)
    assert all(len(row["snapshot_hash"]) == 64 for row in rows)
    assert {
        row["reason_code"] for row in rows if row["reason_code"] is not None
    } >= {"consent_missing", "variable_missing"}
    missing = next(row for row in rows if row["reason_code"] == "variable_missing")
    assert missing["missing_variables"] == ["first_name"]
    consent = next(row for row in rows if row["reason_code"] == "consent_missing")
    assert consent["missing_variables"] == []

    with db_engine.connect() as connection:
        after = connection.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM messages) AS messages, "
                "(SELECT COUNT(*) FROM delivery_attempts) AS delivery_attempts, "
                "(SELECT COUNT(*) FROM quota_reservations) AS quota_reservations, "
                "(SELECT COUNT(*) FROM job_runs "
                " WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                " AND kind IN ('message_delivery','message_template_sync')) "
                " AS provider_jobs"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).mappings().one()
    assert dict(after) == dict(before) == {
        "messages": 0,
        "delivery_attempts": 0,
        "quota_reservations": 0,
        "provider_jobs": 0,
    }


def test_recipient_preview_requires_current_validation(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    before = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews",
        headers=ORIGIN,
    )
    assert before.status_code == 409

    _run_campaign_validation(
        client,
        editor,
        campaign,
        "recipient-preview-expiry",
    )
    changed = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"name": "Changed after validation"},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert changed.status_code == 200
    stale = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews",
        headers=ORIGIN,
    )
    assert stale.status_code == 409


def test_recipient_preview_hides_old_rows_after_failed_revalidation(
    client,
    campaign_setup,
    db_engine,
    monkeypatch,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    first = _run_campaign_validation(
        client,
        editor,
        campaign,
        "recipient-preview-first-success",
    )
    assert first["status"] == "succeeded"

    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="recipient-preview-second-failure",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202

    def fail_validation(*args, **kwargs):
        raise ValueError("forced failure")

    monkeypatch.setattr(
        campaign_validation_service,
        "_run_validation",
        fail_validation,
    )
    assert process_next_campaign_validation() is True
    failed = client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]
    assert failed["status"] == "failed"
    assert client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews",
        headers=ORIGIN,
    ).status_code == 409
    with db_engine.connect() as connection:
        validation_hash = connection.execute(
            text(
                "SELECT validation_hash FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": campaign_setup["tenant"]["id"], "id": campaign["id"]},
        ).scalar_one()
    assert validation_hash is None


def test_recipient_preview_permissions_and_tenant_scope(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    _run_campaign_validation(
        client,
        editor,
        campaign,
        "recipient-preview-permissions",
    )

    campaign_setup["switch"](campaign_setup["reader"])
    denied = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews",
        headers=ORIGIN,
    )
    assert denied.status_code == 403

    editor = campaign_setup["switch"](campaign_setup["editor"])
    assert client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews",
        headers=ORIGIN,
    ).status_code == 200

    campaign_setup["switch"](campaign_setup["other_editor"])
    assert client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews",
        headers=ORIGIN,
    ).status_code == 404
    assert client.get(
        "/api/v1/campaigns/"
        f"{campaign['id']}/recipient-previews"
        f"?contact_id={campaign_setup['contacts']['alice']['id']}",
        headers=ORIGIN,
    ).status_code == 404


def test_recipient_preview_contact_filter_and_bound_cursor(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    _run_campaign_validation(
        client,
        editor,
        campaign,
        "recipient-preview-cursor",
    )

    first = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews?limit=2",
        headers=ORIGIN,
    )
    assert first.status_code == 200
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    second = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews"
        f"?limit=2&cursor={cursor}",
        headers=ORIGIN,
    )
    assert second.status_code == 200
    first_ids = {row["contact_id"] for row in first.json()["data"]}
    second_ids = {row["contact_id"] for row in second.json()["data"]}
    assert first_ids.isdisjoint(second_ids)

    changed = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews"
        f"?limit=2&contact_id={campaign_setup['contacts']['alice']['id']}"
        f"&cursor={cursor}",
        headers=ORIGIN,
    )
    assert changed.status_code == 400

    filtered = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews"
        f"?contact_id={campaign_setup['contacts']['alice']['id']}",
        headers=ORIGIN,
    )
    assert filtered.status_code == 200
    assert [row["contact_id"] for row in filtered.json()["data"]] == [
        campaign_setup["contacts"]["alice"]["id"]
    ]

    forged = campaign_cursor.encode_recipient_preview_cursor(
        str(uuid.uuid4()),
        tenant_id=campaign_setup["tenant"]["id"],
        campaign_id=campaign["id"],
        config_hash=campaign["config_hash"],
        contact_id=None,
    )
    forged_response = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews"
        f"?limit=2&cursor={forged}",
        headers=ORIGIN,
    )
    assert forged_response.status_code == 400


def test_recipient_preview_tolerates_contact_without_phone(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    _run_campaign_validation(
        client,
        editor,
        campaign,
        "recipient-preview-no-phone",
    )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE contacts SET phone_e164=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": campaign_setup["tenant"]["id"],
                "id": campaign_setup["contacts"]["alice"]["id"],
            },
        )

    response = client.get(
        f"/api/v1/campaigns/{campaign['id']}/recipient-previews"
        f"?contact_id={campaign_setup['contacts']['alice']['id']}",
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"][0]["phone_masked"] == ""


def test_expired_validation_result_is_rejected(client, campaign_setup, db_engine):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-expired-validation",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    assert process_next_campaign_validation() is True
    job = client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaign_validations "
                "SET expires_at=UTC_TIMESTAMP(6) - INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": campaign_setup["tenant"]["id"],
                "id": job["result_resource"]["id"],
            },
        )
    expired = client.get(job["result_resource"]["url"], headers=ORIGIN)
    assert expired.status_code == 409


def test_latest_marketing_grant_overrides_earlier_withdraw(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(
        client,
        editor,
        campaign_setup,
        recipient_filter={
            "contact_ids": [campaign_setup["contacts"]["regranted"]["id"]]
        },
        variable_bindings={
            "first_name": {
                "source": "recipient.display_name",
            }
        },
    ).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-regranted-validation",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    assert process_next_campaign_validation() is True
    job = client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]
    result = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    assert result["eligible_count"] == 1
    assert result["errors"] == []


def test_latest_marketing_withdraw_suppresses_even_when_contact_flag_is_stale(
    client,
    campaign_setup,
    db_engine,
):
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE contacts SET suppressed=0 "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:contact,'-',''))"
            ),
            {
                "tenant": campaign_setup["tenant"]["id"],
                "contact": campaign_setup["contacts"]["blocked"]["id"],
            },
        )

    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(
        client,
        editor,
        campaign_setup,
        recipient_filter={
            "contact_ids": [campaign_setup["contacts"]["blocked"]["id"]]
        },
        variable_bindings={
            "first_name": {
                "source": "recipient.display_name",
            }
        },
    ).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-withdrawn-validation",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    assert process_next_campaign_validation() is True
    job = client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]
    result = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    assert result["eligible_count"] == 0
    assert result["suppressed_count"] == 1
    assert result["errors"] == []

    with Session(db_engine) as session:
        recipient = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == campaign_setup["tenant"]["id"],
                CampaignRecipient.campaign_id == campaign["id"],
                CampaignRecipient.contact_id
                == campaign_setup["contacts"]["blocked"]["id"],
            )
        ).scalar_one()
    assert recipient.eligibility == "suppressed"
    assert recipient.reason_code == "contact_suppressed"


def test_import_filter_uses_only_selected_rows_and_missing_variables(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    payload = _create_campaign(
        client,
        editor,
        campaign_setup,
        recipient_filter={
            "import_id": campaign_setup["import_id"],
            "contact_ids": [
                campaign_setup["contacts"]["alice"]["id"],
                campaign_setup["contacts"]["bob"]["id"],
                campaign_setup["contacts"]["missing"]["id"],
            ],
        },
        variable_bindings={
            "first_name": {
                "source": "recipient.variables.first_name",
            }
        },
    )
    assert payload.status_code == 201, payload.text
    campaign = payload.json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-import-validate",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    assert process_next_campaign_validation() is True
    result_url = client.get(
        queued.json()["data"]["status_url"], headers=ORIGIN
    ).json()["data"]["result_resource"]["url"]
    result = client.get(result_url, headers=ORIGIN).json()["data"]
    assert result["eligible_count"] == 1
    assert any(error["code"] == "VARIABLE_MISSING" for error in result["errors"])


def test_campaign_permissions_cross_tenant_and_duplicate_validation_replay(
    client,
    campaign_setup,
    record_property,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = _create_campaign(client, editor, campaign_setup)
    campaign = created.json()["data"]
    validate_key = "campaign-replay-validation-key"
    first = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(editor, key=validate_key, version=campaign["version"]),
    )
    replay = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(editor, key=validate_key, version=campaign["version"]),
    )
    _assert_job_replay(first, replay, record_property)

    reader = campaign_setup["switch"](campaign_setup["reader"])
    assert client.get(f"/api/v1/campaigns/{campaign['id']}", headers=ORIGIN).status_code == 200
    assert client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(reader, key="reader-validation-key", version=campaign["version"]),
    ).status_code == 403
    campaign_setup["switch"](campaign_setup["other_editor"])
    assert client.get(
        f"/api/v1/campaigns/{campaign['id']}",
        headers=ORIGIN,
    ).status_code == 404


def test_acceptance_campaign_object_isolated_in_mysql(
    client, make_campaign_setup, db_engine, monkeypatch, record_property
):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[4] / "scripts"))
    from f11_01a_acceptance_db import verify_database_isolation

    primary, isolated = make_campaign_setup(), make_campaign_setup()
    seed = {key: {"tenant_id": setup["tenant"]["id"]} for key, setup in (
        ("primary", primary), ("isolated", isolated)
    )}
    ids = []
    for setup in (primary, isolated):
        actor = setup["switch"](setup["editor"])
        created = _create_campaign(client, actor, setup)
        assert created.status_code == 201
        ids.append(created.json()["data"]["id"])
    assert ids[0] != ids[1]
    # B owns a readable campaign, but not the exact campaign just created by A.
    for name, object_id, expected in (("own", ids[1], 200), ("foreign", ids[0], 404)):
        response = client.get(f"/api/v1/campaigns/{object_id}", headers=ORIGIN)
        record_property(f"{name}_http", response.status_code)
        assert response.status_code == expected
    with Session(db_engine) as session:
        a, b = verify_database_isolation(session, seed, ids[0])
        record_property("primary_matches", a)
        record_property("isolated_matches", b)
        with pytest.raises(AssertionError, match="object isolation"):
            verify_database_isolation(session, seed, str(uuid.uuid4()))


def test_template_cursor_rejects_changed_filters(client, campaign_setup):
    campaign_setup["switch"](campaign_setup["editor"])
    first = client.get("/api/v1/message-templates?limit=1", headers=ORIGIN)
    assert first.status_code == 200
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    changed = client.get(
        f"/api/v1/message-templates?limit=1&locale=zz&cursor={cursor}",
        headers=ORIGIN,
    )
    assert changed.status_code == 400

def test_patch_invalidates_validation_hash_and_requires_cas(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = _create_campaign(client, editor, campaign_setup)
    campaign = created.json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(editor, key="patch-validation-key", version=campaign["version"]),
    )
    assert queued.status_code == 202
    assert process_next_campaign_validation() is True
    job = client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]

    patched = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"name": "Updated campaign"},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert patched.status_code == 200
    assert patched.json()["data"]["version"] == campaign["version"] + 1
    stale_result = client.get(job["result_resource"]["url"], headers=ORIGIN)
    assert stale_result.status_code == 409
    stale = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"name": "Stale update"},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert stale.status_code == 409
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT validation_hash FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": campaign_setup["tenant"]["id"], "id": campaign["id"]},
        ).one()
    assert row[0] is None


def test_validation_worker_fails_closed_after_permission_revocation(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="revoked-permission-validation",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM role_permissions "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND role_id=UNHEX(REPLACE(:role,'-','')) "
                "AND permission_code='campaigns.edit'"
            ),
            {
                "tenant": campaign_setup["tenant"]["id"],
                "role": editor["role_id"],
            },
        )
    assert process_next_campaign_validation() is True
    job = client.get(
        queued.json()["data"]["status_url"],
        headers=ORIGIN,
    ).json()["data"]
    assert job["status"] == "failed"
    assert job["error_code"] == "INITIATOR_PERMISSION_REVOKED"
    campaign_now = client.get(
        f"/api/v1/campaigns/{campaign['id']}",
        headers=ORIGIN,
    )
    assert campaign_now.json()["data"]["status"] == "draft"


def test_expired_running_validation_is_reclaimed_with_new_generation(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="expired-validation-reclaim",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    first_claim = campaign_validation_service._claim_next_validation()
    assert first_claim is not None
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=:expired "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:job,'-',''))"
            ),
            {
                "expired": datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1),
                "tenant": first_claim[0],
                "job": first_claim[1],
            },
        )

    second_claim = campaign_validation_service._claim_next_validation()

    assert second_claim is not None
    assert second_claim[:4] == first_claim[:4]
    assert second_claim[4] == first_claim[4] + 1


def test_stale_validation_generation_cannot_complete_or_fail_new_result(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="stale-validation-generation",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    stale_claim = campaign_validation_service._claim_next_validation()
    assert stale_claim is not None
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=:expired "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:job,'-',''))"
            ),
            {
                "expired": datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1),
                "tenant": stale_claim[0],
                "job": stale_claim[1],
            },
        )
    fresh_claim = campaign_validation_service._claim_next_validation()
    assert fresh_claim is not None
    assert campaign_validation_service._process_claimed_validation(fresh_claim) is True

    assert campaign_validation_service._process_claimed_validation(stale_claim) is False
    with Session(db_engine) as session:
        job = session.get(JobRun, (fresh_claim[0], fresh_claim[1]))
        current_campaign = session.get(Campaign, (fresh_claim[0], fresh_claim[2]))
        validation = session.execute(
            select(CampaignValidation).where(
                CampaignValidation.tenant_id == fresh_claim[0],
                CampaignValidation.job_id == fresh_claim[1],
            )
        ).scalar_one()
    assert job is not None and job.status == "succeeded"
    assert job.lease_generation == fresh_claim[4]
    assert current_campaign is not None
    assert current_campaign.validation_hash == current_campaign.config_hash
    assert validation.validation_token_hash is not None


def test_validation_fails_before_materializing_audience_over_limit(
    client,
    campaign_setup,
    db_engine,
    monkeypatch,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="campaign-audience-limit",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202
    monkeypatch.setattr(campaign_validation_service, "_AUDIENCE_LIMIT", 2)

    assert process_next_campaign_validation() is True

    job = client.get(queued.json()["data"]["status_url"], headers=ORIGIN).json()["data"]
    assert job["status"] == "failed"
    assert job["error_code"] == "CAMPAIGN_AUDIENCE_LIMIT_EXCEEDED"
    with db_engine.connect() as connection:
        recipient_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM campaign_recipients "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND campaign_id=UNHEX(REPLACE(:campaign,'-',''))"
            ),
            {
                "tenant": campaign_setup["tenant"]["id"],
                "campaign": campaign["id"],
            },
        ).scalar_one()
    assert recipient_count == 0


def _set_idempotency_expiry(
    db_engine,
    tenant_id: str,
    operation: str,
    key: str,
    *,
    seconds_from_now: int,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records "
                "SET expires_at = UTC_TIMESTAMP(6) + INTERVAL :offset SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation=:operation AND `key`=:key"
            ),
            {
                "offset": seconds_from_now,
                "tenant": tenant_id,
                "operation": operation,
                "key": key,
            },
        )


def _set_campaign_idempotency_expiry(
    db_engine,
    tenant_id: str,
    key: str,
    *,
    seconds_from_now: int,
) -> None:
    _set_idempotency_expiry(
        db_engine,
        tenant_id,
        "campaign.create",
        key,
        seconds_from_now=seconds_from_now,
    )


def test_campaign_create_expired_idempotency_key_is_not_reused(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    payload = {
        "name": "Expired idempotency campaign",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    headers = _headers(editor, key="campaign-expired-key")
    first = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    first_id = first.json()["data"]["id"]
    _set_campaign_idempotency_expiry(
        db_engine,
        campaign_setup["tenant"]["id"],
        "campaign-expired-key",
        seconds_from_now=-1,
    )

    replay = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert replay.status_code == 201, replay.text
    assert replay.json()["data"]["id"] != first_id
    with db_engine.connect() as connection:
        counts = connection.execute(
            text(
                "SELECT COUNT(*) FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND name='Expired idempotency campaign'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
    assert counts == 2


def test_campaign_create_boundary_expiry_replays_only_before_deadline(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    payload = {
        "name": "Boundary idempotency campaign",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    headers = _headers(editor, key="campaign-boundary-key")
    first = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    _set_campaign_idempotency_expiry(
        db_engine,
        campaign_setup["tenant"]["id"],
        "campaign-boundary-key",
        seconds_from_now=5,
    )

    still_valid = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert still_valid.status_code == 200, still_valid.text
    assert still_valid.json()["data"]["id"] == first.json()["data"]["id"]


def test_concurrent_campaign_create_replay_after_expiry_creates_one_replacement(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    payload = {
        "name": "Concurrent expired campaign",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    headers = _headers(editor, key="campaign-expired-concurrent-key")
    first = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    _set_campaign_idempotency_expiry(
        db_engine,
        campaign_setup["tenant"]["id"],
        "campaign-expired-concurrent-key",
        seconds_from_now=-1,
    )

    # 并发在请求入口同步；过期记录的 DELETE 行锁由 MySQL 串行化，
    # 后到请求必须在唯一键冲突后回读赢家，而不是复用过期记录。
    start = Barrier(2)

    def create():
        start.wait(timeout=10)
        return client.post("/api/v1/campaigns", json=payload, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: create(), range(2)))

    assert sorted(response.status_code for response in responses) == [200, 201]
    campaign_ids = {response.json()["data"]["id"] for response in responses}
    assert len(campaign_ids) == 1
    with db_engine.connect() as connection:
        campaign_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND name='Concurrent expired campaign'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
        record_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='campaign.create' "
                "AND `key`='campaign-expired-concurrent-key'"
            ),
            {"tenant": campaign_setup["tenant"]["id"]},
        ).scalar_one()
    assert campaign_count == 2
    assert record_count == 1


def test_expired_idempotency_delete_does_not_cross_tenant_boundary(
    client,
    campaign_setup,
    db_engine,
):
    """主键是 (tenant_id, id)：只按 id 删会把其他租户同 id 的过期记录一起删掉。"""
    editor = campaign_setup["switch"](campaign_setup["editor"])
    tenant_id = campaign_setup["tenant"]["id"]
    other_tenant_id = campaign_setup["other_tenant"]["id"]
    payload = {
        "name": "Cross tenant idempotency campaign",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    headers = _headers(editor, key="campaign-cross-tenant-key")
    first = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert first.status_code == 201, first.text

    with db_engine.begin() as connection:
        record_id = connection.execute(
            text(
                "SELECT id FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='campaign.create' AND `key`=:key"
            ),
            {"tenant": tenant_id, "key": "campaign-cross-tenant-key"},
        ).scalar_one()
        # 另一租户写一条同主键 id 的过期记录；修好后它不应被租户 A 的清理删掉。
        connection.execute(
            text(
                "INSERT INTO idempotency_records "
                "(tenant_id,id,actor_type,actor_id,operation,`key`,request_hash,"
                "resource_id,http_status,expires_at,created_at,updated_at,version) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),:rid,'member',"
                "UNHEX(REPLACE(:actor,'-','')),'campaign.create',:key,:hash,NULL,201,"
                "UTC_TIMESTAMP(6) - INTERVAL 1 SECOND,UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1)"
            ),
            {
                "tenant": other_tenant_id,
                "rid": record_id,
                "actor": campaign_setup["other_editor"]["id"],
                "key": "campaign-cross-tenant-key",
                "hash": "0" * 64,
            },
        )
    _set_campaign_idempotency_expiry(
        db_engine,
        tenant_id,
        "campaign-cross-tenant-key",
        seconds_from_now=-1,
    )

    replay = client.post("/api/v1/campaigns", json=payload, headers=headers)
    assert replay.status_code == 201, replay.text
    assert replay.json()["data"]["id"] != first.json()["data"]["id"]

    with db_engine.connect() as connection:
        own_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND id=:rid"
            ),
            {"tenant": tenant_id, "rid": record_id},
        ).scalar_one()
        other_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND id=:rid"
            ),
            {"tenant": other_tenant_id, "rid": record_id},
        ).scalar_one()
    assert own_count == 0
    assert other_count == 1


def test_patch_campaign_without_if_match_is_428(client, campaign_setup):
    """PATCH /campaigns/{id} 缺 If-Match → 428；带正确版本则不是 428。"""

    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = _create_campaign(client, editor, campaign_setup)
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]
    url = f"/api/v1/campaigns/{campaign['id']}"

    missing = client.patch(
        url,
        json={"name": "缺头改名"},
        headers=_headers(editor),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.patch(
        url,
        json={"name": "带头改名"},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.json()["data"]["name"] == "带头改名"



def test_validate_campaign_without_if_match_is_428_not_state_conflict(
    client,
    campaign_setup,
):
    """POST /campaigns/{id}/validate 缺 If-Match → 428，带正确版本 → 202。

    api.py:230 在进入 service 之前就调 _if_match_version(request)，
    service.validate_campaign 里版本检查（:463）也在「只有草稿可以验证」（:484）
    之前。所以缺头必须是 428，不能被 409 状态守卫抢先；同时 428 也必须
    先于 Idempotency-Key 的 400，否则「缺头 + 缺键」会静默变成 400。
    """

    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = _create_campaign(client, editor, campaign_setup)
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]
    url = f"/api/v1/campaigns/{campaign['id']}/validate"

    missing = client.post(url, headers=_headers(editor, key="ifmatch-validate-0001"))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    no_key = client.post(url, headers=_headers(editor))
    assert no_key.status_code == 428, no_key.text
    assert no_key.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    accepted = client.post(
        url,
        headers=_headers(
            editor,
            key="ifmatch-validate-0002",
            version=campaign["version"],
        ),
    )
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["data"]["kind"] == "campaign_validate"


def test_validate_campaign_outside_draft_is_409(client, campaign_setup):
    """非草稿再验证 → 409 STATE_CONFLICT（campaigns/service.py:484）。

    第一次 validate 把 status 推到 validating 且不改 version，所以第二次用
    同一个版本、换一个幂等键就会命中「只有草稿可以验证」。
    """

    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup).json()["data"]
    first = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor, key="validate-once-key", version=campaign["version"]
        ),
    )
    assert first.status_code == 202, first.text

    again = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor, key="validate-twice-key", version=campaign["version"]
        ),
    )
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "STATE_CONFLICT"


def test_campaign_create_same_key_different_payload_is_409(client, campaign_setup):
    """同一 Idempotency-Key 换 payload → 409 STATE_CONFLICT（幂等 hash 冲突）。

    来源：campaigns/service.py:261 `find_idempotency_record(..., conflict_message=
    "幂等键已用于不同请求")`；name 进 `_canonical_payload`，所以改名字就会换 hash。
    """

    editor = campaign_setup["switch"](campaign_setup["editor"])
    payload = {
        "name": "幂等原样",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip", "lead"]},
    }
    key = "campaign-idem-conflict-000001"
    first = client.post(
        "/api/v1/campaigns", json=payload, headers=_headers(editor, key=key)
    )
    assert first.status_code == 201, first.text

    changed = client.post(
        "/api/v1/campaigns",
        json={**payload, "name": "改过的名字"},
        headers=_headers(editor, key=key),
    )
    assert changed.status_code == 409, changed.text
    assert changed.json()["error"]["code"] == "STATE_CONFLICT"
    assert changed.json()["error"]["message"] == "幂等键已用于不同请求"
