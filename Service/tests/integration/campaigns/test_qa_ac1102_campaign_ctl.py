"""AC11.02 营销 pause/resume/cancel 验收骨架（QA2 独立链路，待实现 SHA）。

本片只验「命令 + 状态机 + 契约」，不验发送链路（基线无 scheduled/running
写入方、无 campaign_recipients 派发 worker；领取类验收归 F11.01-B）。

预期状态机（SM06 八状态 + API-CONTRACT.md:332）：

    draft / validating  --cancel-->  cancelled
    scheduled / running --pause-->   paused
    paused              --resume(scheduled_at 为未来)--> scheduled
    paused              --resume(无/已到)--> running
    draft/validating/scheduled/running/paused --cancel--> cancelled
    completed / cancelled / failed 为终态，任何变更 409 STATE_CONFLICT

    pause/resume/cancel 均要求精确 If-Match：缺头 428 PRECONDITION_REQUIRED，
    版本不匹配 409 VERSION_CONFLICT（两者不混）。
    已 paused 再 pause -> 409 STATE_CONFLICT（不做幂等 200）；
    draft/validating 允许 cancel；终态记录不被改写（查库断言 status/version 不变）。

两个必红反例（实现落地后按真实函数定位，跑完即还原、产品 diff 0）：
    ① 去掉 pause/resume/cancel 的 If-Match 版本比较
       -> 陈旧版本仍能改，test_stale_if_match_* 必红；
    ② 去掉状态机守卫（allowed-states 判断）
       -> 非法流转成功，test_pause_state_matrix / test_resume_state_matrix /
          test_cancel_state_matrix_* 必红。

实现未落地前整组 skip；实现 SHA 合入后 `QA_CAMPAIGN_CTL_READY=1` 打开。
"""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderSendResult
from app.modules.campaigns import dispatch, service
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations import outbound
from app.modules.conversations.models import Message
from app.modules.identity.models import JobRun

READY = os.environ.get("QA_CAMPAIGN_CTL_READY") == "1"
pytestmark = pytest.mark.skipif(
    not READY, reason="F11.02-B pause/resume/cancel 契约冻结中（等实现 SHA）"
)

ORIGIN = {"Origin": "http://testserver"}
ACTIVITY_STATES = (
    "draft",
    "validating",
    "scheduled",
    "running",
    "paused",
    "completed",
    "cancelled",
    "failed",
)
PAUSE_ALLOWED = {"scheduled", "running"}
RESUME_ALLOWED = {"paused"}
CANCEL_ALLOWED = {"draft", "validating", "scheduled", "running", "paused"}
TERMINAL = {"completed", "cancelled", "failed"}


def _headers(actor: dict, version: int | None = None, key: str | None = None) -> dict[str, str]:
    result = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        result["If-Match"] = f'"{version}"'
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _login(setup: dict) -> dict:
    return setup["switch"](setup["editor"])


def _create_campaign(client, setup: dict, actor: dict | None = None) -> dict:
    actor = actor or _login(setup)
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": "QA AC11.02 campaign",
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
        },
        headers=_headers(actor, key=f"qa-ac1102-{uuid.uuid4()}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _set_status(db_engine, setup: dict, campaign_id: str, status: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaigns SET status=:status, version=version+1 "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"status": status, "tenant": setup["tenant"]["id"], "id": campaign_id},
        )


def _campaign_row(db_engine, setup: dict, campaign_id: str) -> dict:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status, version FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "id": campaign_id},
        ).one()
    return {"status": row.status, "version": row.version}


def _contact_ids(setup: dict, count: int) -> list[str]:
    values = list(setup["contacts"].values())[:count]
    return [value["id"] for value in values]


def _seed_recipient(
    db_engine,
    setup: dict,
    campaign_id: str,
    contact_id: str,
    *,
    eligibility: str = "eligible",
    message_id: str | None = None,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO campaign_recipients "
                "(tenant_id,id,created_at,updated_at,version,campaign_id,contact_id,"
                "step,message_id,eligibility,reason_code,variable_snapshot,rendered_hash) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                "NOW(6),NOW(6),1,UNHEX(REPLACE(:campaign,'-','')),"
                "UNHEX(REPLACE(:contact,'-','')),1,"
                "UNHEX(REPLACE(:message,'-','')),:eligibility,NULL,'{}',:rendered)"
            ),
            {
                "tenant": setup["tenant"]["id"],
                "id": str(uuid.uuid4()),
                "campaign": campaign_id,
                "contact": contact_id,
                "message": message_id,
                "eligibility": eligibility,
                "rendered": uuid.uuid4().hex,
            },
        )


def _recipient_rows(db_engine, setup: dict, campaign_id: str) -> list[tuple]:
    with db_engine.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT contact_id, eligibility, message_id, version "
                    "FROM campaign_recipients WHERE "
                    "tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND campaign_id=UNHEX(REPLACE(:campaign,'-','')) "
                    "ORDER BY contact_id"
                ),
                {"tenant": setup["tenant"]["id"], "campaign": campaign_id},
            ).all()
        ]


def _pause(client, actor, campaign_id, version):
    return client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        json={},
        headers=_headers(actor, version=version),
    )


def _resume(client, actor, campaign_id, version, scheduled_at=None):
    body = {} if scheduled_at is None else {"scheduled_at": scheduled_at}
    return client.post(
        f"/api/v1/campaigns/{campaign_id}/resume",
        json=body,
        headers=_headers(actor, version=version),
    )


def _cancel(client, actor, campaign_id, version):
    return client.post(
        f"/api/v1/campaigns/{campaign_id}/cancel",
        json={},
        headers=_headers(actor, version=version),
    )


def _future_iso() -> str:
    return (datetime.now(UTC) + timedelta(days=1)).isoformat().replace("+00:00", "Z")


def _claim(setup: dict, campaign_id: str):
    """领取入口占位：本片不验发送链路，F11.01-B 落地后按真实 worker 对齐。"""

    from app.workers import campaign_worker

    for name in ("process_next_campaign_send", "process_next_recipient", "tick", "run_once"):
        fn = getattr(campaign_worker, name, None)
        if callable(fn):
            return fn()
    from app.modules.campaigns import dispatch

    for name in ("claim_recipients", "claim_next_batch", "dispatch_due"):
        fn = getattr(dispatch, name, None)
        if callable(fn):
            return fn(tenant_id=setup["tenant"]["id"], campaign_id=campaign_id, limit=10)
    pytest.skip("实现未暴露可调用的领取入口，等 F11.01-B 发送链路")


# ---------------------------------------------------------------- 状态机矩阵


def test_pause_state_matrix(client, db_engine, campaign_setup):
    """pause 只接受 scheduled/running；其余状态 409 STATE_CONFLICT。"""

    setup = campaign_setup
    actor = _login(setup)
    campaign = _create_campaign(client, setup, actor)
    campaign_id = campaign["id"]
    outcomes = {}
    for status in ACTIVITY_STATES:
        _set_status(db_engine, setup, campaign_id, status)
        version = _campaign_row(db_engine, setup, campaign_id)["version"]
        response = _pause(client, actor, campaign_id, version)
        outcomes[status] = response.status_code
        if status in PAUSE_ALLOWED:
            assert response.status_code == 200, (status, response.text)
            assert response.json()["data"]["status"] == "paused"
            assert response.json()["data"]["version"] == version + 1
            assert response.headers.get("ETag") == f'"{version + 1}"'
        else:
            assert response.status_code == 409, (status, response.text)
            assert response.json()["error"]["code"] == "STATE_CONFLICT"
    print(f"QA_PROBE pause_matrix={outcomes}", flush=True)


def test_resume_state_matrix(client, db_engine, campaign_setup):
    """resume 只接受 paused；其余状态 409 STATE_CONFLICT。"""

    setup = campaign_setup
    actor = _login(setup)
    campaign = _create_campaign(client, setup, actor)
    campaign_id = campaign["id"]
    outcomes = {}
    for status in ACTIVITY_STATES:
        _set_status(db_engine, setup, campaign_id, status)
        version = _campaign_row(db_engine, setup, campaign_id)["version"]
        response = _resume(client, actor, campaign_id, version)
        outcomes[status] = response.status_code
        if status in RESUME_ALLOWED:
            assert response.status_code == 200, (status, response.text)
            assert response.json()["data"]["status"] == "running"
            assert response.json()["data"]["version"] == version + 1
            assert response.headers.get("ETag") == f'"{version + 1}"'
        else:
            assert response.status_code == 409, (status, response.text)
            assert response.json()["error"]["code"] == "STATE_CONFLICT"
    print(f"QA_PROBE resume_matrix={outcomes}", flush=True)


def test_cancel_state_matrix_and_terminal_immutable(client, db_engine, campaign_setup):
    """非终态可 cancel；终态 409，且已 cancelled 的行不被改写。"""

    setup = campaign_setup
    actor = _login(setup)
    outcomes = {}
    for status in ACTIVITY_STATES:
        campaign = _create_campaign(client, setup, actor)
        campaign_id = campaign["id"]
        _set_status(db_engine, setup, campaign_id, status)
        version = _campaign_row(db_engine, setup, campaign_id)["version"]
        response = _cancel(client, actor, campaign_id, version)
        outcomes[status] = response.status_code
        if status in CANCEL_ALLOWED:
            assert response.status_code == 200, (status, response.text)
            assert response.json()["data"]["status"] == "cancelled"
            assert response.json()["data"]["version"] == version + 1
            assert response.headers.get("ETag") == f'"{version + 1}"'
        else:
            assert response.status_code == 409, (status, response.text)
            assert response.json()["error"]["code"] == "STATE_CONFLICT"
    print(f"QA_PROBE cancel_matrix={outcomes}", flush=True)

    # 已 cancelled 再 cancel：409，且 status/version 不被改写。
    campaign = _create_campaign(client, setup, actor)
    campaign_id = campaign["id"]
    _set_status(db_engine, setup, campaign_id, "scheduled")
    version = _campaign_row(db_engine, setup, campaign_id)["version"]
    first = _cancel(client, actor, campaign_id, version)
    assert first.status_code == 200, first.text
    after_first = _campaign_row(db_engine, setup, campaign_id)
    again = _cancel(client, actor, campaign_id, after_first["version"])
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "STATE_CONFLICT"
    after_reject = _campaign_row(db_engine, setup, campaign_id)
    assert after_reject["status"] == "cancelled"
    assert after_reject["version"] == after_first["version"]
    assert after_reject == after_first

    # cancel 不改写已物化的收件人事实（accepted/eligible 行原样保留）。
    recipients = _create_campaign(client, setup, actor)
    _set_status(db_engine, setup, recipients["id"], "running")
    contacts = _contact_ids(setup, 2)
    _seed_recipient(db_engine, setup, recipients["id"], contacts[0], eligibility="eligible")
    _seed_recipient(db_engine, setup, recipients["id"], contacts[1], eligibility="pending")
    before = _recipient_rows(db_engine, setup, recipients["id"])
    version = _campaign_row(db_engine, setup, recipients["id"])["version"]
    cancelled = _cancel(client, actor, recipients["id"], version)
    assert cancelled.status_code == 200, cancelled.text
    assert _recipient_rows(db_engine, setup, recipients["id"]) == before


def test_resume_with_future_scheduled_at_goes_scheduled(client, db_engine, campaign_setup):
    """resume 带未来 scheduled_at → scheduled；不带则 running（矩阵已覆盖）。"""

    setup = campaign_setup
    actor = _login(setup)
    campaign = _create_campaign(client, setup, actor)
    campaign_id = campaign["id"]
    _set_status(db_engine, setup, campaign_id, "paused")
    version = _campaign_row(db_engine, setup, campaign_id)["version"]
    resumed = _resume(client, actor, campaign_id, version, scheduled_at=_future_iso())
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["status"] == "scheduled"
    assert resumed.json()["data"]["version"] == version + 1
    assert resumed.headers.get("ETag") == f'"{version + 1}"'


# ---------------------------------------------------------------- 契约：If-Match


def test_stale_if_match_rejected_for_all_transitions(client, db_engine, campaign_setup):
    """缺头 428 PRECONDITION_REQUIRED；版本不匹配 409 VERSION_CONFLICT；状态不变。"""

    setup = campaign_setup
    actor = _login(setup)

    campaign = _create_campaign(client, setup, actor)
    campaign_id = campaign["id"]
    _set_status(db_engine, setup, campaign_id, "running")
    version = _campaign_row(db_engine, setup, campaign_id)["version"]

    for label, missing in (
        ("pause", lambda: _pause(client, actor, campaign_id, None)),
        ("cancel", lambda: _cancel(client, actor, campaign_id, None)),
    ):
        response = missing()
        assert response.status_code == 428, (label, response.text)
        assert response.json()["error"]["code"] == "PRECONDITION_REQUIRED"
        assert _campaign_row(db_engine, setup, campaign_id)["status"] == "running"

    for label, stale in (
        ("pause", lambda: _pause(client, actor, campaign_id, version - 1)),
        ("cancel", lambda: _cancel(client, actor, campaign_id, version - 1)),
    ):
        response = stale()
        assert response.status_code == 409, (label, response.text)
        assert response.json()["error"]["code"] == "VERSION_CONFLICT"
        assert _campaign_row(db_engine, setup, campaign_id)["status"] == "running"

    _set_status(db_engine, setup, campaign_id, "paused")
    version = _campaign_row(db_engine, setup, campaign_id)["version"]
    missing = _resume(client, actor, campaign_id, None)
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"
    stale = _resume(client, actor, campaign_id, version - 1)
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert _campaign_row(db_engine, setup, campaign_id)["status"] == "paused"


# ---------------------------------------------------------------- 依赖发送链路，跳过


class _QaAdapter:
    def __init__(self) -> None:
        self.calls = 0

    def send_template(self, external_id, recipient, template):
        self.calls += 1
        return ProviderSendResult(
            external_message_id=f"wamid.qa-ctl-{self.calls}", status="PENDING"
        )


def _dispatch_seed(db_engine, setup, status: str = "running"):
    from tests.integration.campaigns.test_f11_02_dispatch import _seed_campaign, _settings

    return _seed_campaign(db_engine, setup, status=status), _settings


def _dispatch_messages(db_engine, tenant_id, campaign_id) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == campaign_id,
            )
        ).scalar_one()


def test_pause_blocks_new_claims(client, db_engine, campaign_setup):
    """暂停后 worker 不得再领取/外发：已排队消息保持 queued，adapter 零调用。"""

    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    seeded, _settings = _dispatch_seed(db_engine, setup)
    # 补一条 grant 同意事件：否则「暂停后不外发」会被同意闸兜住，反例吃不到
    # 真正的外发伤害（停止原因不唯一，就不是 pause 守卫的功劳）。
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=seeded["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="grant",
                source="qa-ctl",
                evidence_ref="qa-ctl",
                policy_version="test-policy",
                occurred_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5),
            )
        )
        session.commit()
    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        assert campaign is not None
        version = campaign.version
    service.pause_campaign(
        tenant_id, seeded["campaign_id"], expected_version=version
    )
    adapter = _QaAdapter()
    worked = outbound.process_next_outbound(settings=_settings(), adapter=adapter)
    with Session(db_engine) as session:
        message = session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == seeded["campaign_id"],
            )
        ).scalar_one()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET status='retrying', next_retry_at=NOW(6)-INTERVAL 1 SECOND, "
                "lease_until=NULL WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": seeded["campaign_id"]},
        )
    before_rows = _dispatch_messages(db_engine, tenant_id, seeded["campaign_id"])
    redispatch = dispatch.process_next_dispatch(_settings())
    after_rows = _dispatch_messages(db_engine, tenant_id, seeded["campaign_id"])
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == seeded["campaign_id"],
            )
        ).scalar_one()
        parked = (job.status, job.error_code, job.next_retry_at)
        campaign_state = (campaign.status, campaign.version)
    print(
        f"PAUSE_CLAIM worked={worked} adapter_calls={adapter.calls} "
        f"status={message.status} code={message.error_code} redispatch={redispatch} "
        f"rows_before={before_rows} rows_after={after_rows} "
        f"job={parked} campaign={campaign_state}"
    )
    assert worked is False
    assert adapter.calls == 0
    assert message.status == "queued"
    # 新领取语义（b472155）：领取不再按活动状态过滤，暂停判定落在 process_claimed_dispatch。
    # 所以「暂停后不派发」要卡实质：零新增消息、Job 被重新 park 成 CAMPAIGN_PAUSED、
    # 活动仍是 paused。仅断言 redispatch is False 会绑死旧实现。
    assert after_rows == before_rows == 1
    assert parked[0] == "retrying"
    assert parked[1] == "CAMPAIGN_PAUSED"
    assert parked[2] is None
    assert campaign_state[0] == "paused"


def test_resume_skips_withdrawn_recipients(client, db_engine, campaign_setup):
    """resume 后首批重验：撤回先于物化 -> 零 campaign Message，收件人行 suppressed。"""

    setup = campaign_setup
    seeded, _settings = _dispatch_seed(db_engine, setup)
    tenant_id = setup["tenant"]["id"]
    now = datetime.now(UTC).replace(tzinfo=None)
    # F11.02-B：不在撤回前物化；撤回落在 resume 后的首批重验之前。
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=seeded["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="withdraw",
                source="qa-ac1102",
                evidence_ref="qa-ac1102",
                policy_version="test-policy",
                occurred_at=now,
            )
        )
        session.commit()
    before = _contact_row(db_engine, setup, seeded["contact_id"])
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        version = campaign.version
    paused = service.pause_campaign(
        tenant_id, seeded["campaign_id"], expected_version=version
    )
    resumed = service.resume_campaign(
        tenant_id,
        seeded["campaign_id"],
        expected_version=paused["version"],
        scheduled_at=None,
        authorized_by=setup["editor"]["id"],
    )
    adapter = _QaAdapter()
    worked_dispatch = dispatch.process_next_dispatch(_settings())
    worked = outbound.process_next_outbound(settings=_settings(), adapter=adapter)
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
        recipient = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == seeded["campaign_id"],
            )
        ).scalar_one()
    print(
        f"RESUME_WITHDRAWN resumed={resumed['status']} dispatch={worked_dispatch} "
        f"worker={worked} adapter_calls={adapter.calls} "
        f"eligibility={recipient.eligibility} reason={recipient.reason_code} "
        f"message_id={recipient.message_id}"
    )
    assert worked_dispatch is True
    assert worked is False
    assert adapter.calls == 0
    assert messages == []
    assert recipient.eligibility == "suppressed"
    assert recipient.reason_code == "consent_missing"
    assert recipient.message_id is None
    assert _contact_row(db_engine, setup, seeded["contact_id"]) == before


def test_repeated_claim_does_not_resend(client, db_engine, campaign_setup):
    """崩溃后重领同一 Job 不得对同一收件人重复发送。"""

    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    seeded, _settings = _dispatch_seed(db_engine, setup)
    # 补一条 grant 同意事件：否则「暂停后不外发」会被同意闸兜住，反例吃不到
    # 真正的外发伤害（停止原因不唯一，就不是 pause 守卫的功劳）。
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=seeded["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="grant",
                source="qa-ctl",
                evidence_ref="qa-ctl",
                policy_version="test-policy",
                occurred_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5),
            )
        )
        session.commit()
    assert dispatch.process_next_dispatch(_settings()) is True
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaign_recipients SET message_id=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND campaign_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": seeded["campaign_id"]},
        )
        connection.execute(
            text(
                "UPDATE job_runs SET status='pending', next_retry_at=NOW(6), lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": seeded["campaign_id"]},
        )
    dispatch.process_next_dispatch(_settings())
    with Session(db_engine) as session:
        total = session.execute(
            select(func.count())
            .select_from(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == seeded["campaign_id"],
            )
        ).scalar_one()
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun.status, JobRun.error_code).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == seeded["campaign_id"],
            )
        ).one()
    print(f"REPLAY_MESSAGE_ROWS={total} job={job}")
    assert total == 1
    # 收口口径：消息尚未终结前 Job 停在 retrying 轮询，不提前 succeeded。
    assert (job.status, job.error_code) == ("retrying", None), job


def _contact_row(db_engine, setup: dict, contact_id: str) -> tuple:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT suppressed, version FROM contacts "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:contact,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "contact": contact_id},
        ).one()
    return tuple(row)
