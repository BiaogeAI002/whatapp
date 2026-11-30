"""F11.03 活动报告：真实 HTTP + 真实库，只读派生计数与明细分页。

契约见 docs/api/API-CONTRACT.md 的 API11 F11.03 段。本文件不 mock 任何东西：
报告端点只读 campaign_recipients / messages / job_runs 既有列，测试直接造这些行。
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.conversations.models import Contact, Conversation, Message
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun
from tests.integration.campaigns.conftest import _seed_role

ORIGIN = {"Origin": "http://testserver"}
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


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_report(
    db_engine,
    setup: dict,
    rows: list[dict],
    *,
    campaign_status: str = "running",
    job_count: int = 0,
) -> dict:
    """造一个活动：每行一个联系人 + 会话（+ 可选消息），以及可选 job_runs 时间线。"""

    tenant_id = setup["tenant"]["id"]
    member_id = setup["editor"]["id"]
    campaign_id = str(uuid.uuid4())
    now = _now()
    contact_ids: list[str] = []
    with Session(db_engine) as session:
        session.add(
            Campaign(
                tenant_id=tenant_id,
                id=campaign_id,
                connection_id=setup["connection_id"],
                message_template_id=setup["approved_template"],
                created_by=member_id,
                authorized_by=member_id,
                name="F11.03 report",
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
            contact_id = item.get("contact_id") or str(uuid.uuid4())
            contact_ids.append(contact_id)
            conversation_id = str(uuid.uuid4())
            if item.get("contact_id") is None:
                session.add(
                    Contact(
                        tenant_id=tenant_id,
                        id=contact_id,
                        display_name=f"报告联系人 {index}",
                        phone_e164=None,
                        suppressed=False,
                        tags=[],
                        source="synthetic",
                    )
                )
                session.flush()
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
                session.flush()
            message_id = None
            message_status = item.get("message_status")
            if message_status is not None:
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
                        error_code=item.get("message_error_code"),
                        client_message_id=str(uuid.uuid4()),
                        initiator_type="member",
                        initiator_id=member_id,
                        business_basis_type="campaign_dispatch",
                        business_basis_id=campaign_id,
                        policy_version="campaign-report-test-v1",
                        recipient_snapshot_ciphertext="test-recipient-snapshot",
                        intent_hash="c" * 64,
                        occurred_at=now,
                        created_at=now,
                        updated_at=now,
                        dispatch_generation=0,
                    )
                )
                session.flush()
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    campaign_id=campaign_id,
                    contact_id=contact_id,
                    step=item.get("step", 1),
                    message_id=message_id,
                    eligibility=item["eligibility"],
                    reason_code=item.get("recipient_reason"),
                    variable_snapshot={},
                    rendered_hash="b" * 64,
                )
            )
        for index in range(job_count):
            created = now + timedelta(microseconds=index)
            session.add(
                JobRun(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    kind="campaign_validate" if index % 2 == 0 else "campaign_dispatch",
                    resource_type="campaign",
                    resource_id=campaign_id,
                    initiator_type="member",
                    initiator_id=member_id,
                    expected_resource_version=1,
                    status="succeeded",
                    attempt=1,
                    processed=0,
                    succeeded=0,
                    failed=0,
                    created_at=created,
                    updated_at=created,
                )
            )
        session.commit()
    return {"campaign_id": campaign_id, "contact_ids": contact_ids}


def _report(client, campaign_id: str):
    return client.get(f"/api/v1/campaigns/{campaign_id}/report", headers=ORIGIN)


def _recipients(client, campaign_id: str, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    url = f"/api/v1/campaigns/{campaign_id}/recipients"
    return client.get(f"{url}?{query}" if query else url, headers=ORIGIN)


def _mixed_rows() -> list[dict]:
    rows = [
        {"eligibility": "pending"},
        {"eligibility": "suppressed", "recipient_reason": "contact_suppressed"},
        # eligible 但从未派发：message_id 为空，必须算 queued 而不是被丢弃。
        {"eligibility": "eligible"},
        {"eligibility": "eligible", "message_status": "queued"},
        {"eligibility": "eligible", "message_status": "submitting"},
        {"eligibility": "eligible", "message_status": "retry_wait"},
        {"eligibility": "eligible", "message_status": "accepted"},
        {"eligibility": "eligible", "message_status": "accepted"},
        {"eligibility": "eligible", "message_status": "delivered"},
        {"eligibility": "eligible", "message_status": "read"},
        {
            "eligibility": "eligible",
            "message_status": "failed",
            "message_error_code": "PROVIDER_REJECTED",
        },
        {"eligibility": "eligible", "message_status": "unknown"},
        {
            "eligibility": "eligible",
            "message_status": "cancelled",
            "recipient_reason": "campaign_cancelled",
        },
    ]
    return rows


def test_report_counts_mixed_buckets_and_completed_semantics(
    client, campaign_setup, db_engine
):
    """九桶混合 + completed：accepted≠delivered，completed 不等于全部送达。"""

    setup = campaign_setup
    seed = _seed_report(
        db_engine, setup, _mixed_rows(), campaign_status="completed"
    )
    setup["switch"](setup["reader"])
    response = _report(client, seed["campaign_id"])
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"

    data = response.json()["data"]
    assert set(data) == {
        "campaign_id",
        "campaign_status",
        "scheduled_at",
        "completed",
        "counts",
        "timeline",
        "timeline_truncated",
    }
    counts = data["counts"]
    assert set(counts) == {
        "selected",
        "eligible",
        "suppressed",
        "pending",
        "queued",
        "submitting",
        "retry_wait",
        "accepted",
        "delivered",
        "delivered_total",
        "read",
        "failed",
        "unknown",
        "cancelled",
    }
    # eligible = 九桶之和；selected = pending + suppressed + 九桶之和。
    assert counts["eligible"] == sum(counts[bucket] for bucket in BUCKETS), counts
    assert counts["selected"] == (
        counts["pending"] + counts["suppressed"] + counts["eligible"]
    ), counts
    assert counts["selected"] == len(_mixed_rows())
    # eligible 里 1 条未派发 + 1 条 queued 都落 queued；unknown 单列不并入 failed。
    assert counts["queued"] == 2, counts
    assert counts["accepted"] == 2, counts
    assert counts["delivered"] == 1, counts
    assert counts["read"] == 1, counts
    assert counts["failed"] == 1, counts
    assert counts["unknown"] == 1, counts
    assert counts["cancelled"] == 1, counts
    assert counts["delivered_total"] == counts["delivered"] + counts["read"] == 2
    assert counts["accepted"] != counts["delivered"]
    # completed 只表示处理完成：失败/未知仍可非零，不等于全部 delivered。
    assert data["campaign_status"] == "completed"
    assert data["completed"] is True
    assert counts["failed"] > 0 and counts["unknown"] > 0
    assert counts["delivered_total"] < counts["selected"]
    assert data["timeline"] == []
    assert data["timeline_truncated"] is False


def test_report_keeps_eligible_recipient_without_message(
    client, campaign_setup, db_engine
):
    """明细不许只 inner join messages：message_id 为空的 eligible 行必须在册。"""

    setup = campaign_setup
    seed = _seed_report(
        db_engine,
        setup,
        [
            {"eligibility": "eligible"},  # 未派发
            {"eligibility": "eligible", "message_status": "accepted"},
        ],
        campaign_status="running",
    )
    setup["switch"](setup["reader"])
    report = _report(client, seed["campaign_id"]).json()["data"]["counts"]
    assert report["selected"] == 2
    assert report["eligible"] == 2
    assert report["queued"] == 1, report
    assert report["accepted"] == 1, report

    listed = _recipients(client, seed["campaign_id"])
    assert listed.status_code == 200, listed.text
    rows = listed.json()["data"]
    assert len(rows) == 2, rows
    queued = [row for row in rows if row["status"] == "queued"]
    assert len(queued) == 1, rows
    # 未派发行保留 contact_id，message_id/时间戳为 null，供对账而不是静默丢行。
    assert queued[0]["message_id"] is None
    assert queued[0]["occurred_at"] is None
    assert queued[0]["status_updated_at"] is None
    assert queued[0]["eligibility"] == "eligible"


def test_recipient_pages_filtered_by_status_sum_to_report_bucket(
    client, campaign_setup, db_engine
):
    """status 筛选后逐页明细之和 = report 对应桶；分页锚点按 (contact_id, step)。"""

    setup = campaign_setup
    rows: list[dict] = []
    for _ in range(5):
        rows.append({"eligibility": "eligible", "message_status": "accepted"})
    for _ in range(2):
        rows.append({"eligibility": "eligible", "message_status": "delivered"})
    rows.append({"eligibility": "suppressed"})
    seed = _seed_report(db_engine, setup, rows, campaign_status="running")
    campaign_id = seed["campaign_id"]
    setup["switch"](setup["reader"])
    counts = _report(client, campaign_id).json()["data"]["counts"]

    collected: list[dict] = []
    cursor: str | None = None
    pages = 0
    while True:
        params = {"status": "accepted", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        response = _recipients(client, campaign_id, **params)
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "private, no-store"
        payload = response.json()
        assert payload["page"]["limit"] == 2
        collected.extend(payload["data"])
        pages += 1
        cursor = payload["page"]["next_cursor"]
        if cursor is None:
            break
    assert pages == 3
    assert all(row["status"] == "accepted" for row in collected)
    assert len(collected) == counts["accepted"] == 5
    # 锚点升序：(contact_id, step) 严格递增。
    anchors = [(row["contact_id"], row["step"]) for row in collected]
    assert anchors == sorted(anchors)

    unfiltered = _recipients(client, campaign_id, limit=100).json()["data"]
    assert len(unfiltered) == counts["selected"] == 8


def test_recipient_cursor_is_bound_to_campaign_and_status(
    client, campaign_setup, db_engine
):
    """换 status / 换活动 / 伪造 cursor 一律 400；跨租户或未知活动 404。"""

    setup = campaign_setup
    first = _seed_report(
        db_engine,
        setup,
        [{"eligibility": "eligible", "message_status": "accepted"} for _ in range(3)],
        campaign_status="running",
    )
    # B 复用 A 的前三个 contact（同 step）：跨活动 cursor 的锚点在 B 里真实存在，
    # 只有 cursor 指纹里的 campaign 绑定能把它判死。
    second = _seed_report(
        db_engine,
        setup,
        [{"eligibility": "eligible", "contact_id": cid} for cid in first["contact_ids"][:3]],
        campaign_status="running",
    )
    setup["switch"](setup["reader"])
    page = _recipients(client, first["campaign_id"], limit=1)
    assert page.status_code == 200, page.text
    cursor = page.json()["page"]["next_cursor"]
    assert cursor
    accepted_cursor = _recipients(
        client, first["campaign_id"], status="accepted", limit=1
    ).json()["page"]["next_cursor"]
    assert accepted_cursor

    other_status = _recipients(
        client, first["campaign_id"], status="delivered", limit=1, cursor=accepted_cursor
    )
    assert other_status.status_code == 400, other_status.text
    assert other_status.json()["error"]["code"] == "INVALID_REQUEST"

    # 不带 status 取得的 cursor 再带上 status：锚点行在筛选后依然存在，
    # 只有「cursor 绑定 status」这一条能判死（否则会静默从锚点继续翻页）。
    unfiltered_pages = _recipients(client, first["campaign_id"], limit=1)
    unfiltered_cursor = unfiltered_pages.json()["page"]["next_cursor"]
    assert unfiltered_cursor
    refiltered = _recipients(
        client,
        first["campaign_id"],
        status="accepted",
        limit=1,
        cursor=unfiltered_cursor,
    )
    assert refiltered.status_code == 400, refiltered.text

    other_campaign = _recipients(
        client, second["campaign_id"], limit=1, cursor=cursor
    )
    assert other_campaign.status_code == 400, other_campaign.text

    forged = _recipients(
        client, first["campaign_id"], status="accepted", limit=1, cursor="not-a-cursor"
    )
    assert forged.status_code == 400, forged.text

    unknown = _report(client, str(uuid.uuid4()))
    assert unknown.status_code == 404, unknown.text
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    unknown_list = _recipients(client, str(uuid.uuid4()))
    assert unknown_list.status_code == 404, unknown_list.text

    # 跨租户：另一租户的合法会话读本租户活动 → 同形 404。
    setup["switch"](setup["other_editor"])
    cross = _report(client, first["campaign_id"])
    assert cross.status_code == 404, cross.text
    cross_list = _recipients(client, first["campaign_id"])
    assert cross_list.status_code == 404, cross_list.text


def test_recipient_report_rejects_unknown_status_and_limit(
    client, campaign_setup, db_engine
):
    """status 只接受明细枚举；limit 越界 422（全局 VALIDATION_FAILED 封套）。"""

    setup = campaign_setup
    seed = _seed_report(
        db_engine,
        setup,
        [{"eligibility": "eligible", "message_status": "accepted"}],
        campaign_status="running",
    )
    setup["switch"](setup["reader"])
    bad_status = _recipients(client, seed["campaign_id"], status="bogus")
    assert bad_status.status_code == 422, bad_status.text
    assert bad_status.json()["error"]["code"] == "VALIDATION_FAILED"
    bad_limit = _recipients(client, seed["campaign_id"], limit=101)
    assert bad_limit.status_code == 422, bad_limit.text
    zero_limit = _recipients(client, seed["campaign_id"], limit=0)
    assert zero_limit.status_code == 422, zero_limit.text


def test_report_requires_campaigns_read(
    client, campaign_setup, db_engine, make_user, make_membership
):
    """两条端点都要求既有 campaigns.read：零权限成员 403，reader 200。"""

    setup = campaign_setup
    seed = _seed_report(
        db_engine,
        setup,
        [{"eligibility": "eligible", "message_status": "accepted"}],
        campaign_status="running",
    )
    user = make_user(password_hash=sec.hash_password("campaign-password-123"))
    member = make_membership(
        tenant_id=setup["tenant"]["id"],
        user_id=user["id"],
        login_name=f"campaign-report-denied-{uuid.uuid4().hex[:8]}",
        display_name="report-denied",
        status="active",
    )
    _seed_role(db_engine, setup["tenant"]["id"], member_id=member["id"], codes=())
    setup["switch"](member)
    denied_report = _report(client, seed["campaign_id"])
    assert denied_report.status_code == 403, denied_report.text
    assert denied_report.json()["error"]["code"] == "FORBIDDEN"
    denied_list = _recipients(client, seed["campaign_id"])
    assert denied_list.status_code == 403, denied_list.text

    setup["switch"](setup["reader"])
    assert _report(client, seed["campaign_id"]).status_code == 200
    assert _recipients(client, seed["campaign_id"]).status_code == 200


def test_report_timeline_is_bounded_and_ordered(client, campaign_setup, db_engine):
    """时间线只读 job_runs：created_at,id 升序、最多 50 条、超出置 truncated。"""

    setup = campaign_setup
    seed = _seed_report(
        db_engine,
        setup,
        [{"eligibility": "eligible", "message_status": "accepted"}],
        campaign_status="running",
        job_count=51,
    )
    setup["switch"](setup["reader"])
    data = _report(client, seed["campaign_id"]).json()["data"]
    assert data["timeline_truncated"] is True
    assert len(data["timeline"]) == 50
    assert all(
        event["kind"] in {"campaign_validate", "campaign_dispatch"}
        for event in data["timeline"]
    )
    stamps = [(event["created_at"], event["job_id"]) for event in data["timeline"]]
    assert stamps == sorted(stamps)
    assert set(data["timeline"][0]) == {
        "job_id",
        "kind",
        "status",
        "attempt",
        "created_at",
        "updated_at",
        "error_code",
    }
