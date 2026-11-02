"""F09 service failure and boundary branches."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.conversations.models import Message
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError
from app.modules.keywords import service as keyword_service
from app.modules.keywords.models import KeywordHit, KeywordRuleVersion, KeywordScanRun


def test_non_text_messages_skip_current_and_snapshot_matching(
    db_engine,
    keyword_setup,
):
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (
                keyword_setup["tenant"]["id"],
                keyword_setup["messages"][0]["id"],
            ),
        )
        assert message is not None
        message.kind = "media"
        assert keyword_service.record_message_keyword_hits(session, message) == 0
        assert (
            keyword_service._record_snapshot_hits(
                session,
                message,
                {},
                set(),
            )
            == 0
        )


def test_baseline_capture_updates_only_through_explicit_repeat(
    client,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    first = client.post(
        "/api/v1/keyword-view-baselines",
        json={},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
        },
    )
    second = client.post(
        "/api/v1/keyword-view-baselines",
        json={},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
        },
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["data"]["version"] == 2


def test_rule_filters_and_enable_only_patch_do_not_add_rule_version(
    client,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "边界规则", "mode": "contains", "enabled": True},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-edge-rule-create",
        },
    )
    assert created.status_code == 201
    rule = created.json()["data"]
    patched = keyword_service.patch_keyword_rule(
        keyword_setup["tenant"]["id"],
        actor["member_id"],
        rule["id"],
        expected_version=1,
        changes={"enabled": False},
    )
    assert patched["rule_version"] == 1
    assert patched["version"] == 2

    listed = client.get(
        "/api/v1/keyword-rules",
        params={"q": "边界", "enabled": False, "limit": 100},
        headers={"Origin": "http://testserver"},
    )
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()["data"]] == [rule["id"]]


def test_noop_phrase_and_mode_patch_does_not_add_rule_version(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "重复提交", "mode": "contains", "enabled": True},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-noop-version-create",
        },
    )
    rule = created.json()["data"]

    patched = client.patch(
        f"/api/v1/keyword-rules/{rule['id']}",
        json={"phrase": "重复提交", "mode": "contains"},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "If-Match": f'"{rule["version"]}"',
        },
    )

    assert patched.status_code == 200
    assert patched.json()["data"]["rule_version"] == 1
    with Session(db_engine) as session:
        versions = list(
            session.execute(
                select(KeywordRuleVersion).where(
                    KeywordRuleVersion.tenant_id == keyword_setup["tenant"]["id"],
                    KeywordRuleVersion.rule_id == rule["id"],
                )
            ).scalars()
        )
    assert len(versions) == 1


def test_rule_service_rejects_invalid_values_and_reports_missing_rows(
    client,
    keyword_setup,
):
    tenant_id = keyword_setup["tenant"]["id"]
    member_id = keyword_setup["actors"]["writer"]["member_id"]
    with pytest.raises(ServiceError):
        keyword_service.create_keyword_rule(
            tenant_id,
            member_id,
            phrase=" ",
            mode="contains",
            enabled=True,
            idempotency_key="keyword-edge-invalid-phrase",
        )
    with pytest.raises(ServiceError):
        keyword_service.create_keyword_rule(
            tenant_id,
            member_id,
            phrase="有效",
            mode="unknown",
            enabled=True,
            idempotency_key="keyword-edge-invalid-mode",
        )

    missing_id = str(uuid.uuid4())
    with pytest.raises(ServiceError) as missing_patch:
        keyword_service.patch_keyword_rule(
            tenant_id,
            member_id,
            missing_id,
            expected_version=1,
            changes={"enabled": False},
        )
    assert missing_patch.value.code == RESOURCE_NOT_FOUND
    with pytest.raises(ServiceError) as missing_disable:
        keyword_service.disable_keyword_rule(
            tenant_id,
            missing_id,
            expected_version=1,
        )
    assert missing_disable.value.code == RESOURCE_NOT_FOUND

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "版本规则", "mode": "contains", "enabled": True},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-edge-version-create",
        },
    )
    rule_id = created.json()["data"]["id"]
    with pytest.raises(ServiceError) as stale:
        keyword_service.patch_keyword_rule(
            tenant_id,
            member_id,
            rule_id,
            expected_version=99,
            changes={"enabled": False},
        )
    assert stale.value.code == STATE_CONFLICT
    with pytest.raises(ServiceError) as stale_disable:
        keyword_service.disable_keyword_rule(
            tenant_id,
            rule_id,
            expected_version=99,
        )
    assert stale_disable.value.code == STATE_CONFLICT


def test_scan_service_validates_window_mode_and_hit_filters(
    client,
    db_engine,
    keyword_setup,
):
    tenant_id = keyword_setup["tenant"]["id"]
    member_id = keyword_setup["actors"]["writer"]["member_id"]
    moment = datetime.now(UTC)
    with pytest.raises(ServiceError):
        keyword_service.create_keyword_scan(
            tenant_id,
            member_id,
            mode="range",
            from_at=moment,
            to_at=moment,
        )
    with pytest.raises(ServiceError):
        keyword_service.create_keyword_scan(
            tenant_id,
            member_id,
            mode="unknown",
            from_at=moment - timedelta(minutes=1),
            to_at=moment,
        )

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "筛选命中", "mode": "contains", "enabled": True},
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-edge-filter-create",
        },
    )
    rule_id = created.json()["data"]["id"]
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (tenant_id, keyword_setup["messages"][0]["id"]),
        )
        assert message is not None
        message.body = "筛选命中"
        message.occurred_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
        keyword_service.record_message_keyword_hits(session, message)
        session.commit()
        # 命中时间按实际记录时刻过滤；消息发生时间可在重放或延迟处理时与命中时间不同。
        matched_at = session.execute(
            select(KeywordHit.matched_at).where(
                KeywordHit.tenant_id == tenant_id,
                KeywordHit.rule_id == rule_id,
                KeywordHit.message_id == message.id,
            )
        ).scalar_one()

    rows, _ = keyword_service.list_keyword_hits(
        tenant_id,
        member_id,
        rule_id=rule_id,
        conversation_id=keyword_setup["conversation_id"],
        only_new=False,
        chat_id_query="",
        content_query=None,
        from_at=matched_at - timedelta(seconds=1),
        to_at=matched_at + timedelta(seconds=1),
        include_body=True,
        limit=20,
        cursor=None,
    )
    assert len(rows) == 1


def test_orphan_scan_job_and_stale_lease_finish_are_ignored(
    db_engine,
    keyword_setup,
):
    tenant_id = keyword_setup["tenant"]["id"]
    member_id = keyword_setup["actors"]["writer"]["member_id"]
    orphan_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            JobRun(
                tenant_id=tenant_id,
                kind="keyword_scan",
                resource_type="keyword_scan",
                resource_id=orphan_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=1,
                status="pending",
                attempt=0,
            )
        )
        session.commit()
    assert keyword_service._claim_keyword_scan() is None
    assert keyword_service.process_next_keyword_scan() is False

    with db_engine.begin() as connection:
        connection.execute(
            JobRun.__table__.delete().where(JobRun.resource_id == orphan_id)
        )

    moment = datetime.now(UTC)
    scan = keyword_service.create_keyword_scan(
        tenant_id,
        member_id,
        mode="range",
        from_at=moment - timedelta(hours=1),
        to_at=moment,
    )
    claimed = keyword_service._claim_keyword_scan()
    assert claimed is not None
    keyword_service._finish_keyword_scan(
        scan_id=scan["id"],
        job_id=scan["job_id"],
        processed=0,
        succeeded=0,
        error_code=None,
        lease_generation=claimed[-2] + 1,
    )
    with Session(db_engine) as session:
        job = session.get(JobRun, (tenant_id, scan["job_id"]))
        stored_scan = session.get(KeywordScanRun, (tenant_id, scan["id"]))
        assert job is not None and job.status == "running"
        assert stored_scan is not None and stored_scan.last_success_watermark is None
