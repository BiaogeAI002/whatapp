"""QA 重启重领不重发（F11.01-B 第 5 环）。"""

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.modules.campaigns import dispatch
from app.modules.conversations.models import Message
from app.modules.identity.models import JobRun
from tests.integration.campaigns.test_f11_02_dispatch import _seed_campaign, _settings


def test_restart_reclaim_creates_no_duplicate(db_engine, campaign_setup):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup)
    tenant_id = setup["tenant"]["id"]
    assert dispatch.process_next_dispatch(_settings()) is True
    # 模拟“已插入 Message 但收件人回写前崩溃”：message_id 置空、Job 回到可领取。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaign_recipients SET message_id=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND campaign_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": seeded["campaign_id"]},
        )
    with db_engine.begin() as connection:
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
        rows = session.execute(
            select(Message.client_message_id, func.count())
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == seeded["campaign_id"],
            )
            .group_by(Message.client_message_id)
        ).all()
    with Session(db_engine) as session:
        job_status = session.execute(
            select(JobRun.status, JobRun.error_code).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == seeded["campaign_id"],
            )
        ).one()
    print(f"REPLAY_ROWS={[(cid, n) for cid, n in rows]} job={job_status}")
    assert sum(n for _, n in rows) == 1
    # 收口口径修正后：重领只复用既有 Message（行数=1），但消息尚未终结，
    # Job 停在 retrying 轮询，直到没有 queued/submitting/retry_wait 才 succeeded。
    assert job_status.status == "retrying", job_status
