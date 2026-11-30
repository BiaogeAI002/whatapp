"""QA AC F11.01-B 真实全链：validate → token → schedule → dispatch → 出网 → 重启不重发。"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.providers.base import ProviderSendResult
from app.modules.campaigns import dispatch
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations import outbound
from app.modules.conversations.models import Message, QuotaBucket
from app.modules.identity.models import JobRun

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _settings() -> Settings:
    return Settings(app_env="test")


class _MockAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def send_template(self, external_id, recipient, template):
        # 真实 provider 每条消息给唯一 external id；常量 id 会撞
        # uq_messages_tenant_connection_external_id，是 mock 的问题不是产品问题。
        self.calls.append((external_id, recipient))
        return ProviderSendResult(
            external_message_id=f"wamid.qa-f1101b-{len(self.calls)}", status="PENDING"
        )


def _headers(actor, *, version=None, key=None):
    result = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        result["If-Match"] = f'"{version}"'
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _prepare(db_engine, setup):
    tenant_id = setup["tenant"]["id"]
    editor = setup["editor"]
    now = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE message_templates SET body_schema=:schema "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "schema": json.dumps(
                    {
                        "variables": {"first_name": {"required": False}},
                        "send_v1": {
                            "category": "marketing",
                            "component": "body_text",
                            "parameters": [{"key": "first_name", "required": False}],
                        },
                    }
                ),
                "tenant": tenant_id,
                "id": setup["approved_template"],
            },
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,"
                "role_id,permission_code) VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:role,'-','')),"
                "'messages.send') "
                "ON DUPLICATE KEY UPDATE version=version"
            ),
            {"tenant": tenant_id, "id": str(uuid.uuid4()), "now": now, "role": editor["role_id"]},
        )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE provider_configs SET capabilities=:caps "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {
                "caps": json.dumps(
                    {
                        "messaging": "supported",
                        "send_media": "unverified",
                        "send_template": "supported",
                    }
                ),
                "tenant": tenant_id,
            },
        )
    with Session(db_engine) as session:
        session.add(
            QuotaBucket(
                tenant_id=tenant_id,
                metric="messages",
                period_start=now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
                limit=100,
                reserved=0,
                consumed=0,
            )
        )
        for key in ("alice", "missing", "no_consent"):
            session.add(
                ConsentEvent(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    contact_id=setup["contacts"][key]["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="qa-f1101b",
                    evidence_ref="qa-f1101b",
                    policy_version="test-policy",
                    occurred_at=now - timedelta(minutes=5),
                )
            )
        session.commit()


def _create_campaign(client, setup):
    actor = setup["switch"](setup["editor"])
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": "QA F11.01-B chain",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {"source": "recipient.display_name", "fallback": "customer"}
            },
            "recipient_filter": {"tags": ["vip"]},
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": f"qa-f1101b-{uuid.uuid4()}",
        },
    )
    assert response.status_code == 201, response.text
    return actor, response.json()["data"]


def test_f1101b_full_chain(client, db_engine, campaign_setup):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    actor, campaign = _create_campaign(client, setup)
    campaign_id = campaign["id"]

    validated = client.post(
        f"/api/v1/campaigns/{campaign_id}/validate",
        headers=_headers(actor, version=campaign["version"], key=f"qa-f1101b-val-{uuid.uuid4()}"),
    )
    assert validated.status_code == 202, validated.text
    job_id = validated.json()["data"]["id"]
    assert process_next_campaign_validation() is True

    job = client.get(f"/api/v1/jobs/{job_id}", headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded", job
    validation_url = job["result_resource"]["url"]
    view = client.get(validation_url, headers=ORIGIN).json()["data"]
    print(
        f"VALIDATE job={job['status']} eligible={view['eligible_count']} "
        f"suppressed={view['suppressed_count']} token_len={len(view['validation_token'])}"
    )
    assert view["eligible_count"] > 0

    scheduled_at = (_now() - timedelta(minutes=1)).isoformat() + "Z"
    scheduled = client.post(
        f"/api/v1/campaigns/{campaign_id}/schedule",
        json={"validation_token": view["validation_token"], "scheduled_at": scheduled_at},
        headers=_headers(actor, version=campaign["version"]),
    )
    assert scheduled.status_code == 200, scheduled.text
    assert scheduled.json()["data"]["status"] == "scheduled"
    assert scheduled.json()["data"]["version"] == campaign["version"] + 1
    print(
        f"SCHEDULE status={scheduled.json()['data']['status']} "
        f"version={scheduled.json()['data']['version']}"
    )

    with Session(db_engine) as session:
        jobs = list(
            session.execute(
                select(JobRun).where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.kind == "campaign_dispatch",
                    JobRun.resource_id == campaign_id,
                )
            ).scalars()
        )
    assert len(jobs) == 1

    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        rows = list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )
        recipient_links = sum(
            1
            for recipient in session.execute(
                select(CampaignRecipient).where(
                    CampaignRecipient.tenant_id == tenant_id,
                    CampaignRecipient.campaign_id == campaign_id,
                )
            ).scalars()
            if recipient.message_id
        )
    # 原先 DISPATCHED 诊断行的断言化：每个 eligible 收件人都回写了 message_id。
    assert recipient_links == len(rows)
    print(
        f"DISPATCHED messages={len(rows)} status={sorted({r.status for r in rows})} "
        f"kind={sorted({r.kind for r in rows})} recipient_msg_linked={recipient_links}"
    )
    assert len(rows) == view["eligible_count"]
    assert all(row.status == "queued" and row.kind == "template" for row in rows)
    assert all(row.purpose == "marketing" for row in rows)
    client_ids = sorted(row.client_message_id for row in rows)
    assert client_ids == sorted(
        dispatch.client_message_id_for(
            tenant_id, campaign_id, setup["contacts"][key]["id"], 1
        )
        for key in ("alice", "missing", "no_consent")
    )

    adapter = _MockAdapter()
    for _ in range(6):
        if not outbound.process_next_outbound(settings=_settings(), adapter=adapter):
            break
    with Session(db_engine) as session:
        sent_rows = list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )
    assert all(row.status == "accepted" for row in sent_rows), [r.status for r in sent_rows]
    assert len(adapter.calls) == len(rows)
    print(
        f"OUTBOUND statuses={sorted({r.status for r in sent_rows})} "
        f"error_codes={sorted({str(r.error_code) for r in sent_rows})} "
        f"adapter_calls={len(adapter.calls)}"
    )

    # 重启不重发：把同一 Job 重新置回可领取，再驱动一次派发 worker。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET status='pending', next_retry_at=NOW(6), lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) "
                "AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    dispatch.process_next_dispatch(_settings())
    with Session(db_engine) as session:
        replay = session.execute(
            select(Message.client_message_id, func.count())
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == campaign_id,
            )
            .group_by(Message.client_message_id)
        ).all()
    assert len(replay) == len(rows)
    assert all(count == 1 for _, count in replay)
    print(
        f"RESTART_REPLAY per_client_id={[(cid, n) for cid, n in replay]} "
        f"total={sum(n for _, n in replay)}"
    )


def _schedule_chain(client, setup):
    """创建→验证→排期（scheduled_at 设为未来，暂不物化）。"""
    actor = setup["switch"](setup["editor"])
    created = client.post(
        "/api/v1/campaigns",
        json={
            "name": "QA F11.01-B gate",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {"source": "recipient.display_name", "fallback": "customer"}
            },
            "recipient_filter": {"tags": ["vip"]},
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": f"qa-gate-{uuid.uuid4()}",
        },
    )
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]
    validated = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(actor, version=campaign["version"], key=f"qa-gate-val-{uuid.uuid4()}"),
    )
    assert validated.status_code == 202, validated.text
    assert process_next_campaign_validation() is True
    job = client.get(
        f"/api/v1/jobs/{validated.json()['data']['id']}", headers=ORIGIN
    ).json()["data"]
    view = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    return actor, campaign, view


def test_f1101b_completion_settlement(client, db_engine, campaign_setup):
    """完成收口：有未终结消息时不得 completed；全部终结后 completed + version+1 + Job succeeded。"""
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    actor, campaign, view = _schedule_chain(client, setup)
    campaign_id = campaign["id"]
    future = (_now() + timedelta(minutes=5)).isoformat() + "Z"
    scheduled = client.post(
        f"/api/v1/campaigns/{campaign_id}/schedule",
        json={"validation_token": view["validation_token"], "scheduled_at": future},
        headers=_headers(actor, version=campaign["version"]),
    )
    assert scheduled.status_code == 200, scheduled.text
    # 到期前不物化：Job 不是 running，也没有消息。
    dispatch.process_next_dispatch(_settings())
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == campaign_id,
            )
        ).scalar_one()
        before = session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == tenant_id, Message.business_basis_id == campaign_id)
        ).scalar_one()
        print(f"COMPLETION_BEFORE_DUE messages={before} job={job.status}")
        assert before == 0
        assert job.status != "running"

    # 时钟推进：把 scheduled_at 与 next_retry_at 拨到过去，等价于到期。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaigns SET scheduled_at=NOW(6)-INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=NOW(6)-INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign_row = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == campaign_id,
            )
        ).scalar_one()
        queued = session.execute(
            select(func.count())
            .select_from(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_id == campaign_id,
                Message.status.in_(("queued", "submitting", "retry_wait")),
            )
        ).scalar_one()
        version_after_materialize = campaign_row.version
        status_after_materialize = campaign_row.status
        job_after_materialize = job.status
    print(
        f"COMPLETION_WHILE_UNFINISHED status={status_after_materialize} "
        f"queued={queued} job={job_after_materialize}"
    )
    assert queued > 0
    assert status_after_materialize != "completed"
    assert job_after_materialize == "retrying"

    adapter = _MockAdapter()
    for _ in range(6):
        if not outbound.process_next_outbound(settings=_settings(), adapter=adapter):
            break
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=NOW(6)-INTERVAL 1 SECOND, status='retrying' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign_row = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == campaign_id,
            )
        ).scalar_one()
        statuses = sorted(
            {
                row.status
                for row in session.execute(
                    select(Message).where(
                        Message.tenant_id == tenant_id,
                        Message.business_basis_id == campaign_id,
                    )
                ).scalars()
            }
        )
    print(
        f"COMPLETION_FINAL status={campaign_row.status} version={campaign_row.version} "
        f"job={job.status} messages={statuses} adapter_calls={len(adapter.calls)}"
    )
    assert statuses == ["accepted"]
    assert campaign_row.status == "completed"
    assert campaign_row.version > version_after_materialize
    assert job.status == "succeeded"


def test_f1101b_resume_future_scheduled_at_gate(client, db_engine, campaign_setup):
    """resume 到未来 scheduled_at：到期前不物化，到期后才领取。"""
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    actor, campaign, view = _schedule_chain(client, setup)
    campaign_id = campaign["id"]
    past = (_now() - timedelta(minutes=1)).isoformat() + "Z"
    scheduled = client.post(
        f"/api/v1/campaigns/{campaign_id}/schedule",
        json={"validation_token": view["validation_token"], "scheduled_at": past},
        headers=_headers(actor, version=campaign["version"]),
    )
    assert scheduled.status_code == 200, scheduled.text
    scheduled_version = scheduled.json()["data"]["version"]

    paused = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers=_headers(actor, version=scheduled_version),
    )
    assert paused.status_code == 200, paused.text
    future = (_now() + timedelta(minutes=30)).isoformat() + "Z"
    resumed = client.post(
        f"/api/v1/campaigns/{campaign_id}/resume",
        json={"scheduled_at": future},
        headers=_headers(actor, version=paused.json()["data"]["version"]),
    )
    print(
        f"RESUME_FUTURE http={resumed.status_code} "
        f"state={resumed.json().get('data', {}).get('status')}"
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["status"] == "scheduled"

    dispatch.process_next_dispatch(_settings())
    with Session(db_engine) as session:
        before = session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == tenant_id, Message.business_basis_id == campaign_id)
        ).scalar_one()
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == campaign_id,
            )
        ).scalar_one()
        campaign_row = session.get(Campaign, (tenant_id, campaign_id))
    print(
        f"RESUME_FUTURE_BEFORE_DUE messages={before} job={job.status} "
        f"campaign={campaign_row.status}"
    )
    assert before == 0
    assert job.status != "running"

    # 时钟推进：把 scheduled_at 与 job 的 next_retry_at 拨到过去。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaigns SET scheduled_at=NOW(6)-INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=NOW(6)-INTERVAL 1 SECOND, status='retrying' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        after = session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == tenant_id, Message.business_basis_id == campaign_id)
        ).scalar_one()
    print(f"RESUME_FUTURE_AFTER_DUE messages={after}")
    assert after > 0


def test_f1101b_cancel_within_live_lease_settles_on_reclaim(client, db_engine, campaign_setup):
    """有效租约内取消 -> 租约过期后重领一次：Job cancelled、活动仍 cancelled、零 Message。

    回归 b472155 的修复点：领取不再按 campaign.status 过滤，否则这类 Job 会永久卡在
    running（cancel 对有效租约只写取消意图，持锁 worker 若已死亡就没人收口）。
    """
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    actor, campaign, view = _schedule_chain(client, setup)
    campaign_id = campaign["id"]
    past = (_now() - timedelta(minutes=1)).isoformat() + "Z"
    scheduled = client.post(
        f"/api/v1/campaigns/{campaign_id}/schedule",
        json={"validation_token": view["validation_token"], "scheduled_at": past},
        headers=_headers(actor, version=campaign["version"]),
    )
    assert scheduled.status_code == 200, scheduled.text
    version = scheduled.json()["data"]["version"]

    # 先领一次且不执行批次：Job 进入 running 并持有有效租约（模拟持锁 worker）。
    claimed = dispatch.claim_next_dispatch()
    assert claimed is not None
    job_id = claimed[1]
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
        ).scalar_one()
        assert job.status == "running"
        assert job.lease_until is not None
        lease_live = job.lease_until > _now()

    # 有效租约内取消：只写取消意图，Job 保持 running，活动立即 cancelled，零消息。
    cancelled = client.post(
        f"/api/v1/campaigns/{campaign_id}/cancel",
        headers=_headers(actor, version=version),
    )
    assert cancelled.status_code == 200, cancelled.text
    with Session(db_engine) as session:
        campaign_row = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
        ).scalar_one()
        messages = session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == tenant_id, Message.business_basis_id == campaign_id)
        ).scalar_one()
        intent = (job.status, job.cancel_requested_at is not None, job.lease_until is not None)
    print(
        f"CANCEL_WITHIN_LEASE http={cancelled.status_code} campaign={campaign_row.status} "
        f"version={campaign_row.version} job={intent[0]} cancel_intent={intent[1]} "
        f"lease_live={lease_live} messages={messages}"
    )
    assert lease_live is True
    assert cancelled.json()["data"]["status"] == "cancelled"
    assert intent == ("running", True, True)
    assert messages == 0

    # 租约拨到过期：等价于持锁 worker 已死，等待被重领收口。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=NOW(6)-INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": job_id},
        )

    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign_row = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
        ).scalar_one()
        messages = session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == tenant_id, Message.business_basis_id == campaign_id)
        ).scalar_one()
        settled = (job.status, job.error_code, job.lease_until, campaign_row.status)
    print(
        f"CANCEL_SETTLED_ON_RECLAIM job={settled[0]} error_code={settled[1]} "
        f"lease_until={settled[2]} campaign={settled[3]} messages={messages}"
    )
    assert settled == ("cancelled", None, None, "cancelled")
    assert messages == 0

    # 收口后不可被再次领取（不会有幽灵批次）。
    assert dispatch.process_next_dispatch(_settings()) is False
