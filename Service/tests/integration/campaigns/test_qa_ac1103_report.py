"""AC11.03 活动报告独立验收（QA2）：真实 HTTP + 真实 MySQL，只读派生端点。

契约：docs/api/API-CONTRACT.md 的 API11 F11.03 段；AC：docs/quality/ACCEPTANCE.md AC11.03。
本文件自造 campaign_recipients/messages/job_runs 行，不引用实现方的测试文件；
断言覆盖：混合终态、未派发行对账、分页/筛选/cursor 绑定、只读性、时间线。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.conversations.models import Contact, Conversation, Message
from app.modules.identity.models import JobRun

API = "/api/v1"
BUCKETS = (
    "queued",
    "submitting",
    "retry_wait",
    "accepted",
    "delivered",
    "read",
    "failed",
    "unknown",
    "cancelled",
)
COUNT_KEYS = {
    "selected",
    "eligible",
    "suppressed",
    "pending",
    *BUCKETS,
    "delivered_total",
}
# SM12.job 六值：与 JobView.status / chk_job_runs_status 逐字一致。
SIX_JOB_STATUSES = ("pending", "running", "retrying", "succeeded", "failed", "cancelled")


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_campaign(
    db_engine,
    setup: dict,
    rows: list[dict],
    *,
    campaign_status: str = "running",
    jobs: list[dict] | None = None,
    name: str = "AC11.03 报告",
) -> str:
    """每个 row 造一个联系人 +（可选）会话/消息 + 收件人行；jobs 造时间线。"""
    tenant_id = setup["tenant"]["id"]
    member_id = setup["editor"]["id"]
    campaign_id = str(uuid.uuid4())
    now = _now()
    with Session(db_engine) as session:
        session.add(
            Campaign(
                tenant_id=tenant_id,
                id=campaign_id,
                connection_id=setup["connection_id"],
                message_template_id=setup["approved_template"],
                created_by=member_id,
                authorized_by=member_id,
                name=name,
                locale="zh-CN",
                content={},
                audience={},
                variable_bindings={},
                config_hash="a" * 64,
                status=campaign_status,
            )
        )
        session.flush()
        for index, item in enumerate(rows):
            contact_id = str(uuid.uuid4())
            session.add(
                Contact(
                    tenant_id=tenant_id,
                    id=contact_id,
                    display_name=f"AC11.03 联系人 {index}",
                    phone_e164=None,
                    suppressed=False,
                    tags=[],
                    source="synthetic",
                )
            )
            session.flush()  # campaign_recipients 的外键要求联系人先落库
            message_id = None
            message_status = item.get("message_status")
            if message_status is not None:
                conversation_id = str(uuid.uuid4())
                session.add(
                    Conversation(
                        tenant_id=tenant_id,
                        id=conversation_id,
                        connection_id=setup["connection_id"],
                        contact_id=contact_id,
                        last_message_seq=1,
                        archived=False,
                        starred=False,
                    )
                )
                message_id = str(uuid.uuid4())
                session.add(
                    Message(
                        tenant_id=tenant_id,
                        id=message_id,
                        conversation_id=conversation_id,
                        connection_id=setup["connection_id"],
                        seq=1,
                        direction="outbound",
                        kind="template",
                        purpose="marketing",
                        status=message_status,
                        error_code=item.get("error_code"),
                        client_message_id=str(uuid.uuid4()),
                        initiator_type="member",
                        initiator_id=member_id,
                        business_basis_type="campaign_dispatch",
                        business_basis_id=campaign_id,
                        policy_version="ac1103-qa2-v1",
                        recipient_snapshot_ciphertext="qa2-snapshot",
                        intent_hash="c" * 64,
                        occurred_at=now,
                        created_at=now,
                        updated_at=now,
                        dispatch_generation=0,
                    )
                )
                session.flush()  # 会话与消息先落库，收件人行再引用 message_id
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    campaign_id=campaign_id,
                    contact_id=contact_id,
                    step=item.get("step", 1),
                    message_id=message_id,
                    eligibility=item["eligibility"],
                    reason_code=item.get("reason_code"),
                    variable_snapshot={},
                    rendered_hash="b" * 64,
                )
            )
        for offset, job in enumerate(jobs or []):
            created = now + timedelta(seconds=offset)
            session.add(
                JobRun(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    kind=job["kind"],
                    resource_type="campaign",
                    resource_id=campaign_id,
                    initiator_type="member",
                    initiator_id=member_id,
                    expected_resource_version=1,
                    status=job.get("status", "succeeded"),
                    attempt=1,
                    error_code=job.get("error_code"),
                    created_at=created,
                    updated_at=created,
                )
            )
        session.commit()
    return campaign_id


def _login(setup: dict, who: str = "reader") -> None:
    setup["switch"](setup[who])


def _report(client, campaign_id: str) -> dict:
    response = client.get(f"{API}/campaigns/{campaign_id}/report")
    assert response.status_code == 200, response.text
    return response.json()


def _recipients(client, campaign_id: str, **params):
    response = client.get(f"{API}/campaigns/{campaign_id}/recipients", params=params)
    return response


def _walk(client, campaign_id: str, *, status: str | None = None, limit: int = 2) -> list:
    rows: list = []
    cursor = None
    while True:
        params: dict = {"limit": limit}
        if status is not None:
            params["status"] = status
        if cursor:
            params["cursor"] = cursor
        response = _recipients(client, campaign_id, **params)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["page"]["limit"] == limit
        rows.extend(body["data"])
        cursor = body["page"]["next_cursor"]
        if not cursor:
            return rows
        assert len(rows) < 200, "分页不收敛"


def _nine_sum(counts: dict) -> int:
    return sum(counts[name] for name in BUCKETS)


def _count_rows(db_engine, tenant_id: str, campaign_id: str) -> int:
    with db_engine.connect() as connection:
        return int(
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM campaign_recipients "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND campaign_id=UNHEX(REPLACE(:campaign,'-',''))"
                ),
                {"tenant": tenant_id, "campaign": campaign_id},
            ).scalar_one()
        )


def _snapshot(db_engine) -> dict:
    with db_engine.connect() as connection:
        tables = [
            row[0]
            for row in connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' "
                    "AND table_name <> 'alembic_version' ORDER BY table_name"
                )
            )
        ]
        counts = {
            table: int(
                connection.execute(text(f"SELECT COUNT(*) FROM `{table}`")).scalar_one()
            )
            for table in tables
        }
        columns = [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() ORDER BY table_name, column_name"
                )
            )
        ]
    return {"tables": tables, "counts": counts, "columns": columns}


def _max_updated(db_engine, tenant_id: str) -> dict:
    with db_engine.connect() as connection:
        return {
            table: connection.execute(
                text(f"SELECT MAX(updated_at) FROM `{table}` WHERE tenant_id=:t"),
                {"t": uuid.UUID(tenant_id).bytes},
            ).scalar_one()
            for table in ("campaigns", "campaign_recipients", "messages", "job_runs")
        }


def test_mixed_terminal_states(campaign_setup, client, db_engine):
    setup = campaign_setup
    rows = [
        {"eligibility": "eligible", "message_status": "accepted"},
        {"eligibility": "eligible", "message_status": "accepted"},
        {"eligibility": "eligible", "message_status": "delivered"},
        {"eligibility": "eligible", "message_status": "read"},
        {"eligibility": "eligible", "message_status": "read"},
        {"eligibility": "eligible", "message_status": "failed", "error_code": "PROVIDER_REJECTED"},
        {"eligibility": "eligible", "message_status": "provider_lost"},
        {"eligibility": "eligible", "message_status": "cancelled"},
    ]
    campaign_id = _seed_campaign(
        db_engine, setup, rows, campaign_status="completed", name="AC11.03 mixed"
    )
    _login(setup, "reader")

    report_response = client.get(f"{API}/campaigns/{campaign_id}/report")
    assert report_response.status_code == 200, report_response.text
    assert report_response.headers["cache-control"] == "private, no-store"
    assert "etag" not in report_response.headers
    body = report_response.json()
    assert set(body) == {"data", "trace_id"}
    view = body["data"]
    assert set(view) == {
        "campaign_id",
        "campaign_status",
        "scheduled_at",
        "completed",
        "counts",
        "timeline",
        "timeline_truncated",
    }
    counts = view["counts"]
    assert set(counts) == COUNT_KEYS

    # 混合终态逐桶：accepted/delivered/read/failed/unknown/cancelled 同时存在。
    assert counts["accepted"] == 2
    assert counts["delivered"] == 1
    assert counts["read"] == 2
    assert counts["failed"] == 1
    assert counts["unknown"] == 1
    assert counts["cancelled"] == 1
    # accepted 只表示 provider 受理，不当成 delivered。
    assert counts["delivered_total"] == counts["delivered"] + counts["read"] == 3
    assert counts["accepted"] != counts["delivered_total"]
    # completed 只表示活动处理完成，不等于全部 delivered。
    assert view["campaign_status"] == "completed"
    assert view["completed"] is True
    assert counts["selected"] == 8
    assert counts["delivered_total"] != counts["selected"]
    assert counts["failed"] + counts["unknown"] + counts["cancelled"] == 3
    # 分桶对账：selected = pending + suppressed + 九桶；eligible = 九桶。
    assert counts["eligible"] == _nine_sum(counts) == 8
    assert counts["selected"] == counts["eligible"] + counts["suppressed"] + counts["pending"]
    # unknown 单列，不并入 failed。
    assert counts["failed"] == 1
    assert counts["unknown"] == 1

    # 明细按同一派生规则回读；unknown 保留 message_id 供对账。
    unknown_rows = _walk(client, campaign_id, status="unknown", limit=10)
    assert len(unknown_rows) == 1 and unknown_rows[0]["status"] == "unknown"
    assert unknown_rows[0]["message_id"] is not None
    failed_rows = _walk(client, campaign_id, status="failed", limit=10)
    assert len(failed_rows) == 1
    assert failed_rows[0]["reason_code"] == "PROVIDER_REJECTED"
    assert len(_walk(client, campaign_id, status="read", limit=10)) == 2

    # 明细端点同样只读、private, no-store，列表信封是 data/page/trace_id。
    detail_response = _recipients(client, campaign_id, limit=3)
    assert detail_response.status_code == 200, detail_response.text
    assert detail_response.headers["cache-control"] == "private, no-store"
    detail_body = detail_response.json()
    assert set(detail_body) == {"data", "page", "trace_id"}
    assert set(detail_body["page"]) == {"limit", "next_cursor"}

    print(
        "PROBE mixed "
        f"accepted={counts['accepted']} delivered={counts['delivered']} "
        f"read={counts['read']} failed={counts['failed']} unknown={counts['unknown']} "
        f"cancelled={counts['cancelled']} delivered_total={counts['delivered_total']} "
        f"selected={counts['selected']} completed={view['completed']}"
    )


def test_undispatched_recipients_reconcile(campaign_setup, client, db_engine):
    setup = campaign_setup
    rows = [
        {"eligibility": "pending"},
        {"eligibility": "suppressed", "reason_code": "consent_missing"},
        {"eligibility": "eligible"},
        {"eligibility": "eligible"},
        {"eligibility": "eligible"},
        {"eligibility": "eligible", "message_status": "accepted"},
        {"eligibility": "eligible", "message_status": "accepted"},
        {"eligibility": "eligible", "message_status": "delivered"},
        {"eligibility": "eligible", "message_status": "delivered"},
        {"eligibility": "eligible", "message_status": "read"},
        {"eligibility": "eligible", "message_status": "failed", "error_code": "PROVIDER_REJECTED"},
        {"eligibility": "eligible", "message_status": "provider_lost"},
    ]
    campaign_id = _seed_campaign(db_engine, setup, rows, name="AC11.03 undispatched")
    _login(setup, "reader")

    view = _report(client, campaign_id)["data"]
    counts = view["counts"]
    db_total = _count_rows(db_engine, setup["tenant"]["id"], campaign_id)
    assert db_total == 12

    # 真实数字对账：pending=1、suppressed=1、queued=3（message_id IS NULL 的未派发行）。
    assert counts["pending"] == 1
    assert counts["suppressed"] == 1
    assert counts["queued"] == 3
    assert counts["accepted"] == 2
    assert counts["delivered"] == 2
    assert counts["read"] == 1
    assert counts["failed"] == 1
    assert counts["unknown"] == 1
    assert counts["cancelled"] == 0
    assert counts["submitting"] == 0
    assert counts["retry_wait"] == 0
    assert counts["eligible"] == _nine_sum(counts) == 10
    assert counts["selected"] == counts["eligible"] + counts["suppressed"] + counts["pending"]
    assert counts["selected"] == counts["pending"] + counts["suppressed"] + _nine_sum(counts)
    assert counts["selected"] == db_total

    detail = _walk(client, campaign_id, limit=5)
    assert len(detail) == counts["selected"]
    undispatched = [row for row in detail if row["message_id"] is None]
    assert len(undispatched) == 5
    assert sorted(row["status"] for row in undispatched) == [
        "pending",
        "queued",
        "queued",
        "queued",
        "suppressed",
    ]
    assert len(_walk(client, campaign_id, status="queued", limit=2)) == counts["queued"]

    print(
        "PROBE undispatched "
        f"selected={counts['selected']} eligible={counts['eligible']} "
        f"pending={counts['pending']} suppressed={counts['suppressed']} "
        f"queued={counts['queued']} nine_sum={_nine_sum(counts)} db_rows={db_total} "
        f"detail_rows={len(detail)} detail_null_message_id={len(undispatched)}"
    )


def test_pagination_filter_and_cursor_binding(campaign_setup, client, db_engine):
    setup = campaign_setup
    rows = (
        [{"eligibility": "eligible", "message_status": "delivered"}] * 5
        + [{"eligibility": "eligible", "message_status": "read"}] * 2
        + [{"eligibility": "eligible", "message_status": "failed"}] * 3
        + [{"eligibility": "eligible", "message_status": "accepted"}]
        + [{"eligibility": "eligible"}] * 2
    )
    campaign_a = _seed_campaign(db_engine, setup, rows, name="AC11.03 page A")
    campaign_b = _seed_campaign(
        db_engine,
        setup,
        [
            {"eligibility": "eligible", "message_status": "delivered"},
            {"eligibility": "eligible"},
        ],
        name="AC11.03 page B",
    )
    _login(setup, "reader")

    counts = _report(client, campaign_a)["data"]["counts"]
    assert counts["delivered"] == 5 and counts["read"] == 2 and counts["failed"] == 3
    assert counts["queued"] == 2 and counts["selected"] == 13

    # 筛选后逐页明细之和 === report 对应桶。
    delivered = _walk(client, campaign_a, status="delivered", limit=2)
    assert len(delivered) == counts["delivered"] == 5
    failed = _walk(client, campaign_a, status="failed", limit=2)
    assert len(failed) == counts["failed"] == 3
    # 不筛选的整页走完 === selected，且按 (contact_id, step) 升序。
    everything = _walk(client, campaign_a, limit=5)
    assert len(everything) == counts["selected"] == 13
    keys = [(row["contact_id"], row["step"]) for row in everything]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)

    # 取三种 cursor：无筛选、status=delivered、活动 A。
    first_page = _recipients(client, campaign_a, limit=2).json()
    no_filter_cursor = first_page["page"]["next_cursor"]
    assert no_filter_cursor
    filtered_cursor = _recipients(client, campaign_a, status="delivered", limit=2).json()[
        "page"
    ]["next_cursor"]
    assert filtered_cursor

    # 不带筛选的 cursor 拿去带 status 复用 -> 400。
    reuse_filtered = _recipients(client, campaign_a, status="delivered", cursor=no_filter_cursor)
    assert reuse_filtered.status_code == 400, reuse_filtered.text
    # status 筛选生成的 cursor 拿去不带 status 复用 -> 400。
    reuse_unfiltered = _recipients(client, campaign_a, cursor=filtered_cursor)
    assert reuse_unfiltered.status_code == 400, reuse_unfiltered.text
    # 用 A 活动的 cursor 去 B 活动 -> 400。
    cross_campaign = _recipients(client, campaign_b, cursor=no_filter_cursor)
    assert cross_campaign.status_code == 400, cross_campaign.text

    # 非法 limit / status -> 422；垃圾 cursor -> 400。
    assert _recipients(client, campaign_a, limit=0).status_code == 422
    assert _recipients(client, campaign_a, limit=101).status_code == 422
    assert _recipients(client, campaign_a, status="bogus").status_code == 422
    garbage = _recipients(client, campaign_a, cursor="not-a-cursor")
    assert garbage.status_code == 400, garbage.text

    # 跨租户 / 未知 campaign -> 404（两个端点都查）。
    _login(setup, "other_editor")
    for path in ("report", "recipients"):
        cross = client.get(f"{API}/campaigns/{campaign_a}/{path}")
        assert cross.status_code == 404, cross.text
        unknown = client.get(f"{API}/campaigns/{uuid.uuid4()}/{path}")
        assert unknown.status_code == 404, unknown.text

    print(
        "PROBE paging "
        f"selected={counts['selected']} delivered_pages={len(delivered)} "
        f"failed_pages={len(failed)} walk_all={len(everything)} "
        "cursor_no_filter_with_status=400 cursor_status_without=400 "
        "cursor_cross_campaign=400 limit0=422 limit101=422 bad_status=422 "
        "cross_tenant=404 unknown=404"
    )


def test_read_only_snapshot(campaign_setup, client, db_engine):
    setup = campaign_setup
    rows = [
        {"eligibility": "eligible", "message_status": "delivered"},
        {"eligibility": "eligible", "message_status": "read"},
        {"eligibility": "eligible"},
        {"eligibility": "suppressed", "reason_code": "consent_missing"},
    ]
    campaign_id = _seed_campaign(
        db_engine, setup, rows, jobs=[{"kind": "campaign_validate"}], name="AC11.03 readonly"
    )
    _login(setup, "reader")

    before = _snapshot(db_engine)
    before_updated = _max_updated(db_engine, setup["tenant"]["id"])
    before_campaign = client.get(f"{API}/campaigns/{campaign_id}").json()["data"]

    for _ in range(2):
        assert _report(client, campaign_id)["data"]["counts"]["selected"] == 4
        assert len(_walk(client, campaign_id, limit=2)) == 4

    after = _snapshot(db_engine)
    after_updated = _max_updated(db_engine, setup["tenant"]["id"])
    after_campaign = client.get(f"{API}/campaigns/{campaign_id}").json()["data"]

    assert after["tables"] == before["tables"]
    assert after["columns"] == before["columns"]
    assert after["counts"] == before["counts"]
    assert after_updated == before_updated
    assert after_campaign["status"] == before_campaign["status"]
    assert after_campaign["version"] == before_campaign["version"]

    print(
        "PROBE readonly "
        f"tables={len(before['tables'])} columns={len(before['columns'])} "
        f"rowcounts_equal=True updated_at_equal=True "
        f"campaign_status={after_campaign['status']} version={after_campaign['version']}"
    )


def test_timeline_order_and_truncation(campaign_setup, client, db_engine):
    setup = campaign_setup
    campaign_id = _seed_campaign(
        db_engine,
        setup,
        [{"eligibility": "eligible"}],
        jobs=[
            {"kind": "campaign_validate", "status": "succeeded"},
            {"kind": "campaign_dispatch", "status": "failed", "error_code": "PROVIDER_TIMEOUT"},
            {"kind": "campaign_validate", "status": "running"},
        ],
        name="AC11.03 timeline",
    )
    _login(setup, "reader")

    view = _report(client, campaign_id)["data"]
    assert [event["kind"] for event in view["timeline"]] == [
        "campaign_validate",
        "campaign_dispatch",
        "campaign_validate",
    ]
    assert view["timeline"][1]["status"] == "failed"
    assert view["timeline"][1]["error_code"] == "PROVIDER_TIMEOUT"
    assert view["timeline_truncated"] is False

    many_id = _seed_campaign(
        db_engine,
        setup,
        [{"eligibility": "eligible"}],
        jobs=[{"kind": "campaign_dispatch"} for _ in range(51)],
        name="AC11.03 timeline 51",
    )
    many = _report(client, many_id)["data"]
    assert len(many["timeline"]) == 50
    assert many["timeline_truncated"] is True
    created = [event["created_at"] for event in many["timeline"]]
    assert created == sorted(created)

    # --- status 收口：timeline[].status 只能是 SM12.job 六值 ---
    six_id = _seed_campaign(
        db_engine,
        setup,
        [{"eligibility": "eligible"}],
        jobs=[
            {"kind": "campaign_dispatch", "status": status} for status in SIX_JOB_STATUSES
        ],
        name="AC11.03 timeline six",
    )
    six_view = _report(client, six_id)["data"]
    six_statuses = [event["status"] for event in six_view["timeline"]]
    # 六个合法值都能原样出现，响应字段不会退化成任意字符串。
    assert six_statuses == list(SIX_JOB_STATUSES)
    assert set(six_statuses) == set(SIX_JOB_STATUSES)

    # 枚举外值连库都落不了：job_runs 的 CHECK 是真实兜底，故响应不可能透出未知值。
    with pytest.raises((IntegrityError, OperationalError)) as excinfo:
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO job_runs "
                    "(tenant_id,id,created_at,updated_at,version,kind,resource_type,"
                    "resource_id,initiator_type,initiator_id,expected_resource_version,"
                    "processed,succeeded,failed,status,attempt,lease_generation) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:job,'-','')),:now,:now,1,'campaign_dispatch',"
                    "'campaign',UNHEX(REPLACE(:campaign,'-','')),'member',"
                    "UNHEX(REPLACE(:member,'-','')),1,0,0,0,:status,1,0)"
                ),
                {
                    "tenant": setup["tenant"]["id"],
                    "job": str(uuid.uuid4()),
                    "campaign": six_id,
                    "member": setup["editor"]["id"],
                    "status": "out_of_enum",
                    "now": _now(),
                },
            )
    enum_error = str(excinfo.value)
    assert "chk_job_runs_status" in enum_error or "3819" in enum_error

    after_six = _report(client, six_id)["data"]
    assert [event["status"] for event in after_six["timeline"]] == list(SIX_JOB_STATUSES)

    # 绕过 CHECK 的遗留/损坏行（正常写入不可能）：端点必须 fail-closed，
    # 不得以 200 把未知值透出；临时拆 CHECK，跑完恢复。
    with db_engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE job_runs DROP CHECK chk_job_runs_status")
    try:
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO job_runs "
                    "(tenant_id,id,created_at,updated_at,version,kind,resource_type,"
                    "resource_id,initiator_type,initiator_id,expected_resource_version,"
                    "processed,succeeded,failed,status,attempt,lease_generation) VALUES ("
                    "UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:job,'-','')),"
                    ":now,:now,1,'campaign_dispatch','campaign',"
                    "UNHEX(REPLACE(:campaign,'-','')),'member',"
                    "UNHEX(REPLACE(:member,'-','')),1,0,0,0,'out_of_enum',1,0)"
                ),
                {
                    "tenant": setup["tenant"]["id"],
                    "job": str(uuid.uuid4()),
                    "campaign": six_id,
                    "member": setup["editor"]["id"],
                    "now": _now(),
                },
            )
        # 不重抛服务端异常，拿真实 HTTP 响应（生产 500 不携带未知值）。
        raw_client = TestClient(client.app, raise_server_exceptions=False)
        raw_client.cookies.update(client.cookies)
        leaked = raw_client.get(f"{API}/campaigns/{six_id}/report")
        assert leaked.status_code == 500, leaked.text
        assert "out_of_enum" not in leaked.text
    finally:
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM job_runs WHERE tenant_id="
                    "UNHEX(REPLACE(:tenant,'-','')) AND status='out_of_enum'"
                ),
                {"tenant": setup["tenant"]["id"]},
            )
            connection.exec_driver_sql(
                "ALTER TABLE job_runs ADD CONSTRAINT chk_job_runs_status CHECK ("
                "CAST(status AS BINARY) IN (CAST('pending' AS BINARY), "
                "CAST('running' AS BINARY), CAST('retrying' AS BINARY), "
                "CAST('succeeded' AS BINARY), CAST('failed' AS BINARY), "
                "CAST('cancelled' AS BINARY)))"
            )

    print(
        "PROBE timeline "
        f"initial_kinds={[e['kind'] for e in view['timeline']]} "
        f"truncated_rows={len(many['timeline'])} truncated={many['timeline_truncated']} "
        f"enum_statuses={six_statuses} "
        f"out_of_enum_insert=rejected({enum_error.splitlines()[0][:70]}) "
        f"bypass_check_status={leaked.status_code} leaked={('out_of_enum' in leaked.text)}"
    )
