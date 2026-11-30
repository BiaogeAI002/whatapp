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


def _seed_sendable_template(db_engine, setup) -> str:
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
    return template_id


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
    template_id = _seed_sendable_template(db_engine, setup)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,"
                "role_id,permission_code) VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:role,'-','')),"
                "'messages.send')"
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
                content={},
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
        dbg = session.execute(
            select(JobRun).where(JobRun.tenant_id == setup["tenant"]["id"])
        ).scalar_one()
        print("DEBUG", dbg.status, dbg.error_code, dbg.attempt)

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
        assert job.status == "succeeded"

    # 重领不会重发：同一确定性键复用同一条 Message。
    assert dispatch.process_next_dispatch(_settings()) is False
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

    # 物化一条 queued 消息（经真实派发路径），再让 message worker 判定。
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        assert session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
            )
        ).scalar_one() is not None
    worked, claim = outbound._claim_next(_settings())
    assert worked is True and claim is None
    with Session(db_engine) as session:
        denied = session.execute(
            select(Message).where(Message.tenant_id == tenant_id)
        ).scalar_one()
        assert denied.status == "cancelled"
        assert denied.error_code in {"consent_missing", "recipient_snapshot_invalid"}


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
