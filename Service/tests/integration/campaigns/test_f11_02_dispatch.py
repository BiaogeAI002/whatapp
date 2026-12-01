"""F11.01-B 派发链路：物化、暂停排除、同意闸（真实库，无 mock transport）。"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.campaigns import dispatch
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations import outbound
from app.modules.conversations.models import Contact, Message, QuotaBucket
from app.modules.identity.models import JobRun

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _member_id(setup) -> str:
    return setup["editor"]["id"]


def _seed_sendable_template(db_engine, setup) -> tuple[str, dict]:
    template_id = str(uuid.uuid4())
    now = _now()
    body_schema = {
        "variables": ["first_name"],
        "send_v1": {
            "category": "marketing",
            "component": "body_text",
            "parameters": [{"key": "first_name", "required": False}],
        },
    }
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO message_templates (tenant_id,id,created_at,updated_at,version,"
                "connection_id,external_id,name,locale,template_version,approval,body_schema) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:connection,'-','')),:external_id,'campaign-tpl','zh-CN',1,"
                "'approved',:schema)"
            ),
            {
                "tenant": setup["tenant"]["id"],
                "id": template_id,
                "now": now,
                "connection": setup["connection_id"],
                "external_id": f"ext-{uuid.uuid4().hex[:8]}",
                "schema": json.dumps(body_schema),
            },
        )
    return template_id, body_schema


def _seed_campaign(
    db_engine,
    setup,
    *,
    status: str = "scheduled",
    with_recipient: bool = True,
) -> dict:
    tenant_id = setup["tenant"]["id"]
    member_id = _member_id(setup)
    contact_id = str(uuid.uuid4())
    campaign_id = str(uuid.uuid4())
    now = _now()
    config_hash = hashlib.sha256(b"dispatch").hexdigest()
    template_id, template_body = _seed_sendable_template(db_engine, setup)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,"
                "role_id,permission_code) VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:role,'-','')),"
                "'messages.send') "
                "ON DUPLICATE KEY UPDATE version=version"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": now,
                "role": setup["editor"]["role_id"],
            },
        )
    with Session(db_engine) as session:
        session.add(
            Contact(
                tenant_id=tenant_id,
                id=contact_id,
                display_name="Synthetic",
                phone_e164="8613800000001",
                suppressed=False,
                tags=[],
                source="synthetic",
            )
        )
        session.flush()
        # 验证期只把已有 marketing grant 的联系人记为 eligible；派发会再次重验，
        # 所以测试种子必须带上一条早于任何撤回的 grant。
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=contact_id,
                channel="whatsapp",
                purpose="marketing",
                action="grant",
                source="synthetic",
                evidence_ref="synthetic",
                policy_version="test-policy",
                occurred_at=now - timedelta(hours=1),
            )
        )
        session.add(
            Campaign(
                tenant_id=tenant_id,
                id=campaign_id,
                connection_id=setup["connection_id"],
                message_template_id=template_id,
                created_by=member_id,
                authorized_by=member_id,
                name="Dispatch campaign",
                locale="zh-CN",
                content=template_body,
                audience={},
                variable_bindings={
                    "first_name": {"source": "recipient.display_name", "fallback": "customer"}
                },
                config_hash=config_hash,
                status=status,
                scheduled_at=now,
                version=1,
            )
        )
        session.flush()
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
        if with_recipient:
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    campaign_id=campaign_id,
                    contact_id=contact_id,
                    step=1,
                    eligibility="eligible",
                    variable_snapshot={"first_name": "Alice"},
                    rendered_hash="a" * 64,
                )
            )
        session.add(
            JobRun(
                tenant_id=tenant_id,
                kind="campaign_dispatch",
                resource_type="campaign",
                resource_id=campaign_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=1,
                status="pending",
                processed=0,
                succeeded=0,
                failed=0,
                attempt=0,
                next_retry_at=now,
            )
        )
        session.commit()
    return {"campaign_id": campaign_id, "contact_id": contact_id}


def _settings() -> Settings:
    return Settings(app_env="test")


def test_dispatch_materializes_once_with_deterministic_client_id(db_engine, campaign_setup):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup)
    tenant_id = setup["tenant"]["id"]

    dispatch.process_next_dispatch(_settings())
    with Session(db_engine) as session:
        messages = list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == seeded["campaign_id"],
                )
            ).scalars()
        )
        assert len(messages) == 1
        message = messages[0]
        assert message.status == "queued"
        assert message.kind == "template"
        assert message.purpose == "marketing"
        assert message.client_message_id == dispatch.client_message_id_for(
            tenant_id, seeded["campaign_id"], seeded["contact_id"], 1
        )
        recipient = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == seeded["campaign_id"],
            )
        ).scalar_one()
        assert recipient.message_id == message.id
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == seeded["campaign_id"],
            )
        ).scalar_one()
        # 物化完还只是 retrying：消息仍 queued，不能提前收口。
        assert job.status == "retrying"
        assert job.error_code is None
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        assert campaign is not None
        # scheduled -> running 的收口必须 version+1。
        assert campaign.status == "running"
        assert campaign.version == 2

    # 重领不会重发：同一确定性键复用同一条 Message。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=UTC_TIMESTAMP(6) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": seeded["campaign_id"]},
        )
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        count = len(
            list(
                session.execute(
                    select(Message.id).where(
                        Message.tenant_id == tenant_id,
                        Message.business_basis_type == "campaign_dispatch",
                    )
                ).scalars()
            )
        )
    assert count == 1


def test_paused_campaign_messages_are_excluded_from_claim(db_engine, campaign_setup):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    # 先经真实派发物化出 queued 消息，再把活动置 paused。
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        assert campaign is not None
        campaign.status = "paused"
        session.commit()
    worked, claim = outbound._claim_next(_settings())
    assert (worked, claim) == (False, None)


def test_withdrawn_consent_denies_campaign_message(db_engine, campaign_setup):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    now = _now()
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=seeded["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="withdraw",
                source="synthetic",
                evidence_ref="synthetic",
                policy_version="test-policy",
                occurred_at=now - timedelta(minutes=1),
            )
        )
        session.commit()

    # F11.02-B：撤回先于物化 -> 派发重验直接跳过，零 campaign Message。
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        assert session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
            )
        ).scalar_one_or_none() is None
        recipient = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == seeded["campaign_id"],
            )
        ).scalar_one()
        assert recipient.eligibility == "suppressed"
        assert recipient.reason_code == "consent_missing"
        assert recipient.message_id is None
        assert session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one().reserved == 0


def test_renewed_lease_blocks_second_worker_from_reclaiming(db_engine, campaign_setup, monkeypatch):
    """租约续期生效：原租约过期后续租，第二个 worker 不能重领同一 Job。"""

    import time as _time

    setup = campaign_setup
    _seed_campaign(db_engine, setup, status="running")
    monkeypatch.setattr(dispatch, "_LEASE_SECONDS", 0.2)
    claimed = dispatch.claim_next_dispatch()
    assert claimed is not None
    tenant, job_id, _campaign, _version, generation = claimed
    _time.sleep(0.3)  # 原租约已过期
    dispatch._renew_lease(tenant, job_id, generation)
    assert dispatch.claim_next_dispatch() is None, "续租后租约仍在未来，不能被第二个 worker 抢走"


def test_pause_keeps_queued_messages_until_resume(client, db_engine, campaign_setup):
    """pause 不写终态：queued 行数与状态不变，resume 后继续可发。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        before = list(
            session.execute(
                select(Message.status, Message.error_code).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                )
            ).all()
        )
    assert before == [("queued", None)]

    editor = setup["switch"](setup["editor"])
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        assert campaign is not None
        version = campaign.version
    paused = client.post(
        f"/api/v1/campaigns/{seeded['campaign_id']}/pause",
        headers={**ORIGIN, "X-CSRF-Token": editor["csrf"], "If-Match": f'"{version}"'},
    )
    assert paused.status_code == 200, paused.text
    with Session(db_engine) as session:
        after = list(
            session.execute(
                select(Message.status, Message.error_code).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                )
            ).all()
        )
    assert after == before, "pause 只延后，不得写终态或改状态"

    version = paused.json()["data"]["version"]
    resumed = client.post(
        f"/api/v1/campaigns/{seeded['campaign_id']}/resume",
        headers={**ORIGIN, "X-CSRF-Token": editor["csrf"], "If-Match": f'"{version}"'},
        json={},
    )
    assert resumed.status_code == 200, resumed.text
    with Session(db_engine) as session:
        still = list(
            session.execute(
                select(Message.status).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                )
            ).scalars()
        )
    assert still == ["queued"]


def _force_job_ready(db_engine, tenant_id: str, campaign_id: str) -> None:
    """把 Job 的 next_retry_at 拉到过去，模拟「下一次检查时间已到」。"""

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=UTC_TIMESTAMP(6), lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )


def _campaign_messages(db_engine, tenant_id: str, campaign_id: str):
    with Session(db_engine) as session:
        return list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )


def test_dispatch_completes_campaign_only_after_messages_terminal(db_engine, campaign_setup):
    """没有未终结消息才 running -> completed；version+1 且 Job succeeded。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    campaign_id = seeded["campaign_id"]

    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert campaign.status == "running"
        assert job.status == "retrying"
        assert job.next_retry_at is not None
        version_before = campaign.version

    # 消息仍是 queued：下一轮检查只能继续 retrying，不能提前收口。
    _force_job_ready(db_engine, tenant_id, campaign_id)
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert campaign.status == "running"
        assert job.status == "retrying"

    # 消息终结后收口。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE messages SET status='accepted' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND business_basis_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    _force_job_ready(db_engine, tenant_id, campaign_id)
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert campaign.status == "completed"
        assert campaign.version == version_before + 1
        assert job.status == "succeeded"
        assert job.error_code is None
        assert job.expected_resource_version == campaign.version

    # completed 之后不再领取。
    _force_job_ready(db_engine, tenant_id, campaign_id)
    assert dispatch.process_next_dispatch(_settings()) is False


def test_pause_parks_job_and_resume_to_future_waits_until_due(client, db_engine, campaign_setup):
    """pause park Job；resume 到未来时间后，到期前不物化。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    campaign_id = seeded["campaign_id"]
    assert dispatch.process_next_dispatch(_settings()) is True

    editor = setup["switch"](setup["editor"])
    with Session(db_engine) as session:
        version = session.get(Campaign, (tenant_id, campaign_id)).version
    paused = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers={**ORIGIN, "X-CSRF-Token": editor["csrf"], "If-Match": f'"{version}"'},
    )
    assert paused.status_code == 200, paused.text
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.status == "retrying"
        assert job.error_code == "CAMPAIGN_PAUSED"
        assert job.next_retry_at is None
        assert job.lease_until is None
        paused_generation = job.lease_generation
        version = session.get(Campaign, (tenant_id, campaign_id)).version
    messages_before = len(_campaign_messages(db_engine, tenant_id, campaign_id))

    due = _now() + timedelta(hours=1)
    resumed = client.post(
        f"/api/v1/campaigns/{campaign_id}/resume",
        json={"scheduled_at": due.replace(microsecond=0).isoformat() + "Z"},
        headers={**ORIGIN, "X-CSRF-Token": editor["csrf"], "If-Match": f'"{version}"'},
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["status"] == "scheduled"
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.status == "retrying"
        assert job.error_code is None
        assert job.next_retry_at is not None
        assert job.next_retry_at > _now() + timedelta(minutes=30)
        assert job.lease_generation == paused_generation + 1

    # 到期前：领取不到，也不会物化出新消息。
    assert dispatch.process_next_dispatch(_settings()) is False
    assert len(_campaign_messages(db_engine, tenant_id, campaign_id)) == messages_before
    with Session(db_engine) as session:
        assert session.get(Campaign, (tenant_id, campaign_id)).status == "scheduled"


def test_consecutive_batch_failures_fail_only_after_five(db_engine, campaign_setup, monkeypatch):
    """连续 5 次批次异常才 failed（不是累计 attempt 到 5）。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    campaign_id = seeded["campaign_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("synthetic batch failure")

    monkeypatch.setattr(dispatch, "_materialize_batch", boom)
    for expected in range(1, 5):
        _force_job_ready(db_engine, tenant_id, campaign_id)
        assert dispatch.process_next_dispatch(_settings()) is True
        with Session(db_engine) as session:
            job = session.execute(
                select(JobRun).where(
                    JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
                )
            ).scalar_one()
            assert job.status == "retrying"
            assert job.error_code == "CAMPAIGN_DISPATCH_RETRY"
            assert job.attempt == expected
            assert session.get(Campaign, (tenant_id, campaign_id)).status == "running"

    _force_job_ready(db_engine, tenant_id, campaign_id)
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.status == "failed"
        assert job.error_code == "CAMPAIGN_DISPATCH_FAILED"
        assert job.attempt == 5
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        assert campaign.status == "failed"


def test_successful_batch_resets_failure_streak(db_engine, campaign_setup, monkeypatch):
    """成功批次清零连续失败计数；之后重新从 1 开始计。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    campaign_id = seeded["campaign_id"]
    original = dispatch._materialize_batch

    def boom(*args, **kwargs):
        raise RuntimeError("synthetic batch failure")

    monkeypatch.setattr(dispatch, "_materialize_batch", boom)
    for _ in range(3):
        _force_job_ready(db_engine, tenant_id, campaign_id)
        assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.attempt == 3

    monkeypatch.setattr(dispatch, "_materialize_batch", original)
    _force_job_ready(db_engine, tenant_id, campaign_id)
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.status == "retrying"
        assert job.attempt == 0

    monkeypatch.setattr(dispatch, "_materialize_batch", boom)
    for expected in range(1, 5):
        _force_job_ready(db_engine, tenant_id, campaign_id)
        assert dispatch.process_next_dispatch(_settings()) is True
        with Session(db_engine) as session:
            job = session.execute(
                select(JobRun).where(
                    JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
                )
            ).scalar_one()
            assert job.status == "retrying"
            assert job.attempt == expected


def test_guard_failure_does_not_count_towards_failure_streak(
    db_engine, campaign_setup, monkeypatch
):
    """守卫失败（连接失效）不计入连续失败：attempt 回退，活动 paused。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    campaign_id = seeded["campaign_id"]

    def guard_boom(*args, **kwargs):
        raise dispatch.DispatchGuardError("connection")

    monkeypatch.setattr(dispatch, "_guard", guard_boom)
    _force_job_ready(db_engine, tenant_id, campaign_id)
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.status == "retrying"
        assert job.error_code == "CAMPAIGN_CONNECTION_INACTIVE"
        assert job.next_retry_at is None
        assert job.lease_until is None
        assert job.attempt == 0
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        assert campaign.status == "paused"


def test_cancelled_campaign_job_is_swept_after_lease_expiry(client, db_engine, campaign_setup):
    """取消发生在有效租约内：租约过期后 worker 必须能领到并置 cancelled，且不物化任何 Message。"""

    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    campaign_id = seeded["campaign_id"]

    # 模拟 worker 领到 Job 后被杀：Job running、租约仍在未来，批次没有开始。
    claimed = dispatch.claim_next_dispatch()
    assert claimed is not None
    assert claimed[2] == campaign_id

    editor = setup["switch"](setup["editor"])
    with Session(db_engine) as session:
        version = session.get(Campaign, (tenant_id, campaign_id)).version
    cancelled = client.post(
        f"/api/v1/campaigns/{campaign_id}/cancel",
        headers={**ORIGIN, "X-CSRF-Token": editor["csrf"], "If-Match": f'"{version}"'},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["status"] == "cancelled"
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        # 租约仍有效：cancel 只写取消意图，Job 仍是 running。
        assert job.status == "running"
        assert job.cancel_requested_at is not None

    # 持锁 worker 死亡：租约过期后，领取不再按活动状态过滤，必须能领到并就地置 cancelled。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=UTC_TIMESTAMP(6) - INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id, JobRun.resource_id == campaign_id
            )
        ).scalar_one()
        assert job.status == "cancelled"
        assert job.lease_until is None
        assert session.get(Campaign, (tenant_id, campaign_id)).status == "cancelled"
        assert (
            session.execute(
                select(Message.id).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).first()
            is None
        ), "取消收口不得物化任何 Message"
