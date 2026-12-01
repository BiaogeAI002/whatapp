"""F11.02-B / AC11.02B 派发前逐收件人重验——测试QA2 独立验收（真实 HTTP + 真实 MySQL）。

本文件由 测试QA2 独立编写，不 import BE2 的 test_f11_02b_consent.py。
链路：POST /campaigns -> POST /validate（真实 validation worker）-> 撤回/抑制注入
-> POST /schedule（或 pause/resume）-> campaign_dispatch worker -> DB + GET recipients/report。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.campaigns import dispatch
from app.modules.campaigns.models import CampaignRecipient
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.conversations import outbound
from app.modules.conversations.models import Message, QuotaBucket

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _settings() -> Settings:
    return Settings(app_env="test")


def _rid() -> str:
    return str(uuid.uuid4())


def _headers(actor: dict, *, version: int | None = None, key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


# ---------------------------------------------------------------- 数据准备


def _prepare_template(db_engine, setup: dict) -> None:
    """给夹具 approved 模板补 send_v1 声明（派发守卫要求）；必须在建活动前冻结。"""

    schema = {
        "variables": {"first_name": {"required": False}},
        "send_v1": {
            "category": "marketing",
            "component": "body_text",
            "parameters": [{"key": "first_name", "required": False}],
        },
    }
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE message_templates SET body_schema=:schema "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "schema": json.dumps(schema),
                "tenant": setup["tenant"]["id"],
                "id": setup["approved_template"],
            },
        )


def _seed_bucket(db_engine, tenant_id: str, *, limit: int = 100) -> None:
    month_start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with Session(db_engine) as session:
        session.add(
            QuotaBucket(
                tenant_id=tenant_id,
                metric="messages",
                period_start=month_start,
                limit=limit,
                reserved=0,
                consumed=0,
            )
        )
        session.commit()


def _seed_contacts(db_engine, tenant_id: str, *, tag: str, specs: list[dict]) -> dict[str, str]:
    """按 specs 建联系人与同意事件；返回 key -> contact_id。"""

    ids: dict[str, str] = {}
    now = _now()
    with Session(db_engine) as session:
        for index, spec in enumerate(specs, start=1):
            contact_id = _rid()
            ids[spec["key"]] = contact_id
            session.execute(
                text(
                    "INSERT INTO contacts "
                    "(tenant_id,id,created_at,updated_at,version,phone_e164,display_name,"
                    "tags,source,suppressed,erased_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,:phone,:name,:tags,'qa-ac1102b',:suppressed,:erased_at)"
                ),
                {
                    "tenant": tenant_id,
                    "id": contact_id,
                    "now": now,
                    "phone": spec.get("phone", f"+1555026{index:04d}"),
                    "name": spec.get("display_name", f"QA contact {index}"),
                    "tags": json.dumps([tag]),
                    "suppressed": bool(spec.get("suppressed", False)),
                    "erased_at": spec.get("erased_at"),
                },
            )
            for action, occurred_at in spec.get("consents", []):
                session.execute(
                    text(
                        "INSERT INTO consent_events "
                        "(tenant_id,id,created_at,updated_at,version,contact_id,channel,"
                        "purpose,action,source,evidence_ref,policy_version,occurred_at) "
                        "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                        ":now,:now,1,UNHEX(REPLACE(:contact,'-','')),'whatsapp','marketing',"
                        ":action,'qa-ac1102b','qa-ac1102b-evidence','qa-ac1102b-v1',:occurred_at)"
                    ),
                    {
                        "tenant": tenant_id,
                        "id": _rid(),
                        "now": now,
                        "contact": contact_id,
                        "action": action,
                        "occurred_at": occurred_at,
                    },
                )
        session.commit()
    return ids


def _add_consent(db_engine, tenant_id: str, contact_id: str, action: str, occurred_at) -> None:
    now = _now()
    with Session(db_engine) as session:
        session.execute(
            text(
                "INSERT INTO consent_events "
                "(tenant_id,id,created_at,updated_at,version,contact_id,channel,purpose,"
                "action,source,evidence_ref,policy_version,occurred_at) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":now,:now,1,UNHEX(REPLACE(:contact,'-','')),'whatsapp','marketing',"
                ":action,'qa-ac1102b','qa-ac1102b-evidence','qa-ac1102b-v1',:occurred_at)"
            ),
            {
                "tenant": tenant_id,
                "id": _rid(),
                "now": now,
                "contact": contact_id,
                "action": action,
                "occurred_at": occurred_at,
            },
        )
        session.commit()


# ---------------------------------------------------------------- HTTP 链路


def _create_campaign(client, actor: dict, setup: dict, *, tag: str) -> dict:
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": f"QA AC11.02B {tag}",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {"source": "recipient.display_name", "fallback": "customer"}
            },
            "recipient_filter": {"tags": [tag]},
        },
        headers=_headers(actor, key=f"qa-ac1102b-create-{uuid.uuid4()}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _validate(client, actor: dict, campaign: dict) -> tuple[dict, dict]:
    response = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            actor,
            version=campaign["version"],
            key=f"qa-ac1102b-validate-{uuid.uuid4()}",
        ),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    assert process_next_campaign_validation() is True
    job = client.get(f"/api/v1/jobs/{job_id}", headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded", job
    view = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    return view, job


def _schedule(client, actor: dict, campaign: dict, token: str) -> dict:
    scheduled_at = (_now() - timedelta(minutes=1)).isoformat() + "Z"
    response = client.post(
        f"/api/v1/campaigns/{campaign['id']}/schedule",
        json={"validation_token": token, "scheduled_at": scheduled_at},
        headers=_headers(actor, version=campaign["version"]),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _ready_campaign(
    client, setup: dict, *, tag: str
) -> tuple[dict, dict, dict, dict]:
    """建活动 -> 验证 -> 排期（scheduled）。返回 (actor, campaign, token, validation)。"""

    actor = setup["switch"](setup["editor"])
    campaign = _create_campaign(client, actor, setup, tag=tag)
    view, _job = _validate(client, actor, campaign)
    scheduled = _schedule(client, actor, campaign, view["validation_token"])
    assert scheduled["status"] == "scheduled", scheduled
    return (
        actor,
        {**campaign, "version": scheduled["version"]},
        view["validation_token"],
        view,
    )


def _detail(client, campaign_id: str) -> dict:
    response = client.get(f"/api/v1/campaigns/{campaign_id}", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _recipients(client, campaign_id: str, **query) -> list[dict]:
    params = {key: value for key, value in query.items() if value is not None}
    suffix = "?" + "&".join(f"{key}={value}" for key, value in params.items()) if params else ""
    response = client.get(f"/api/v1/campaigns/{campaign_id}/recipients{suffix}", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _report(client, campaign_id: str) -> dict:
    response = client.get(f"/api/v1/campaigns/{campaign_id}/report", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["data"]


# ---------------------------------------------------------------- DB 断言助手


def _recipients_for(db_engine, tenant_id: str, campaign_id: str) -> dict[str, dict]:
    with Session(db_engine) as session:
        rows = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == campaign_id,
            )
        ).scalars()
        return {
            row.contact_id: {
                "eligibility": row.eligibility,
                "reason_code": row.reason_code,
                "message_id": row.message_id,
                "version": row.version,
                "updated_at": row.updated_at,
            }
            for row in rows
        }


def _campaign_messages(db_engine, tenant_id: str, campaign_id: str) -> list[dict]:
    with Session(db_engine) as session:
        rows = session.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == campaign_id,
            )
        ).scalars()
        return [
            {"id": row.id, "status": row.status, "kind": row.kind, "purpose": row.purpose}
            for row in rows
        ]


def _scalar(db_engine, sql: str, **params):
    with db_engine.connect() as connection:
        return connection.execute(text(sql), params).scalar_one()


def _tenant_scalar(db_engine, table: str, tenant_id: str) -> int:
    return _scalar(
        db_engine,
        f"SELECT COUNT(*) FROM {table} WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))",
        tenant=tenant_id,
    )


def _bucket(db_engine, tenant_id: str) -> tuple[int, int]:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT reserved, consumed FROM quota_buckets "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND metric='messages'"
            ),
            {"tenant": tenant_id},
        ).one()
    return int(row[0]), int(row[1])


def _force_job_ready(db_engine, tenant_id: str, campaign_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=UTC_TIMESTAMP(6), lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )


# ---------------------------------------------------------------- 必测 1


def test_withdraw_before_dispatch_is_suppressed_without_message(client, db_engine, campaign_setup):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    tag = f"qa1102b-withdraw-{uuid.uuid4().hex[:8]}"
    _prepare_template(db_engine, setup)
    _seed_bucket(db_engine, tenant_id)
    contacts = _seed_contacts(
        db_engine,
        tenant_id,
        tag=tag,
        specs=[
            {
                "key": "alice",
                "display_name": "Alice",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            }
        ],
    )

    actor, campaign, _token, view = _ready_campaign(client, setup, tag=tag)
    campaign_id = campaign["id"]
    assert view["eligible_count"] == 1, view
    # 验证后、派发前撤回：consent_events 最新一条变成 withdraw。
    withdraw_at = _now() - timedelta(minutes=1)
    _add_consent(db_engine, tenant_id, contacts["alice"], "withdraw", withdraw_at)

    before_recipient = _recipients_for(db_engine, tenant_id, campaign_id)[contacts["alice"]]
    assert before_recipient["eligibility"] == "eligible"
    assert before_recipient["message_id"] is None

    assert dispatch.process_next_dispatch(_settings()) is True

    rows = _recipients_for(db_engine, tenant_id, campaign_id)
    row = rows[contacts["alice"]]
    assert row["eligibility"] == "suppressed"
    assert row["reason_code"] == "consent_missing"
    assert row["message_id"] is None
    assert row["version"] == before_recipient["version"] + 1
    assert row["updated_at"] >= withdraw_at

    assert _campaign_messages(db_engine, tenant_id, campaign_id) == []
    assert _bucket(db_engine, tenant_id) == (0, 0)
    assert _tenant_scalar(db_engine, "quota_reservations", tenant_id) == 0
    assert _tenant_scalar(db_engine, "message_policy_checks", tenant_id) == 0
    # 没有可领取消息，worker 不产生任何 provider 外发。
    assert outbound._claim_next(_settings()) == (False, None)

    detail = _detail(client, campaign_id)
    assert detail["status"] == "completed", detail
    with db_engine.connect() as connection:
        job_status = connection.execute(
            text(
                "SELECT status FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        ).scalar_one()
    assert job_status == "succeeded"

    api_rows = _recipients(client, campaign_id)
    assert [(item["status"], item["reason_code"]) for item in api_rows] == [
        ("suppressed", "consent_missing")
    ]
    assert api_rows[0]["message_id"] is None
    assert _recipients(client, campaign_id, status="suppressed")
    assert _recipients(client, campaign_id, status="queued") == []
    counts = _report(client, campaign_id)["counts"]
    assert counts["suppressed"] == 1 and counts["eligible"] == 0 and counts["selected"] == 1

    print(
        "PROBE withdraw_before_dispatch "
        f"messages=0 recipient=suppressed reason=consent_missing "
        f"message_id_null={row['message_id'] is None} version={before_recipient['version']}"
        f"->{row['version']} quota={_bucket(db_engine, tenant_id)} "
        f"policy_checks=0 provider_claims=0 campaign={detail['status']}"
    )


# ---------------------------------------------------------------- 必测 2


def test_resume_first_batch_revalidates_withdrawn_recipient(client, db_engine, campaign_setup):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    tag = f"qa1102b-resume-{uuid.uuid4().hex[:8]}"
    _prepare_template(db_engine, setup)
    _seed_bucket(db_engine, tenant_id)
    contacts = _seed_contacts(
        db_engine,
        tenant_id,
        tag=tag,
        specs=[
            {
                "key": "bob",
                "display_name": "Bob",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            }
        ],
    )
    actor, campaign, _token, _view = _ready_campaign(client, setup, tag=tag)
    campaign_id = campaign["id"]

    _add_consent(db_engine, tenant_id, contacts["bob"], "withdraw", _now() - timedelta(minutes=1))

    paused = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers=_headers(actor, version=campaign["version"]),
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["data"]["status"] == "paused"
    resumed = client.post(
        f"/api/v1/campaigns/{campaign_id}/resume",
        json={},
        headers=_headers(actor, version=paused.json()["data"]["version"]),
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["status"] == "running"
    assert resumed.json()["data"]["version"] > paused.json()["data"]["version"]

    assert dispatch.process_next_dispatch(_settings()) is True

    row = _recipients_for(db_engine, tenant_id, campaign_id)[contacts["bob"]]
    assert row["eligibility"] == "suppressed"
    assert row["reason_code"] == "consent_missing"
    assert row["message_id"] is None
    assert _campaign_messages(db_engine, tenant_id, campaign_id) == []
    assert outbound._claim_next(_settings()) == (False, None)

    print(
        "PROBE resume_after_withdraw "
        f"messages=0 recipient=suppressed reason=consent_missing "
        f"claim_after_resume={(False, None)} campaign={_detail(client, campaign_id)['status']}"
    )


# ---------------------------------------------------------------- 必测 3


def test_mixed_batch_materializes_only_eligible_rows(client, db_engine, campaign_setup):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    tag = f"qa1102b-mixed-{uuid.uuid4().hex[:8]}"
    _prepare_template(db_engine, setup)
    _seed_bucket(db_engine, tenant_id)
    contacts = _seed_contacts(
        db_engine,
        tenant_id,
        tag=tag,
        specs=[
            {
                "key": "keep",
                "display_name": "Keep",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            },
            {
                "key": "withdraw_after_validate",
                "display_name": "Withdraw",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            },
            {
                "key": "already_suppressed",
                "display_name": "Suppressed",
                "suppressed": True,
                "consents": [("grant", _now() - timedelta(minutes=10))],
            },
        ],
    )
    _actor, campaign, _token, _view = _ready_campaign(client, setup, tag=tag)
    campaign_id = campaign["id"]
    # 验证时 keep/withdraw 为 eligible，already_suppressed 在验证期就是 suppressed。
    _add_consent(
        db_engine,
        tenant_id,
        contacts["withdraw_after_validate"],
        "withdraw",
        _now() - timedelta(minutes=1),
    )

    assert dispatch.process_next_dispatch(_settings()) is True

    rows = _recipients_for(db_engine, tenant_id, campaign_id)
    assert rows[contacts["keep"]]["eligibility"] == "eligible"
    assert rows[contacts["keep"]]["message_id"] is not None
    assert rows[contacts["withdraw_after_validate"]]["eligibility"] == "suppressed"
    assert rows[contacts["withdraw_after_validate"]]["reason_code"] == "consent_missing"
    assert rows[contacts["already_suppressed"]]["eligibility"] == "suppressed"
    assert rows[contacts["already_suppressed"]]["reason_code"] == "contact_suppressed"
    assert rows[contacts["withdraw_after_validate"]]["message_id"] is None
    assert rows[contacts["already_suppressed"]]["message_id"] is None

    messages = _campaign_messages(db_engine, tenant_id, campaign_id)
    assert len(messages) == 1
    linked = [row for row in rows.values() if row["message_id"] is not None]
    assert len(linked) == 1
    # 每行 message_id 只写一次：唯一消息 id 与唯一收件人映射一一对应。
    assert messages[0]["id"] == linked[0]["message_id"]

    counts = _report(client, campaign_id)["counts"]
    assert counts["selected"] == 3 and counts["suppressed"] == 2 and counts["eligible"] == 1
    assert counts["queued"] == 1
    api_rows = _recipients(client, campaign_id, status="suppressed")
    assert len(api_rows) == 2
    assert {item["reason_code"] for item in api_rows} == {"consent_missing", "contact_suppressed"}

    print(
        "PROBE mixed_batch "
        f"messages=1 eligible_rows=1 suppressed_rows=2 "
        f"reasons=consent_missing+contact_suppressed report="
        f"selected{counts['selected']}/eligible{counts['eligible']}/suppressed{counts['suppressed']}"
    )


# ---------------------------------------------------------------- 必测 4


def test_suppressed_rows_never_rematerialize(client, db_engine, campaign_setup):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    tag = f"qa1102b-replay-{uuid.uuid4().hex[:8]}"
    _prepare_template(db_engine, setup)
    _seed_bucket(db_engine, tenant_id)
    contacts = _seed_contacts(
        db_engine,
        tenant_id,
        tag=tag,
        specs=[
            {
                "key": "carol",
                "display_name": "Carol",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            },
            # 保留一个 eligible 收件人：首批后仍有 queued 消息、Job 停在 retrying，
            # 这样下两轮是「真实再次领取同一 Job」，而不是一个已 succeeded 的 Job 空转。
            {
                "key": "keep",
                "display_name": "Keep",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            },
        ],
    )
    _actor, campaign, _token, view = _ready_campaign(client, setup, tag=tag)
    assert view["eligible_count"] == 2, view
    campaign_id = campaign["id"]
    _add_consent(db_engine, tenant_id, contacts["carol"], "withdraw", _now() - timedelta(minutes=1))

    assert dispatch.process_next_dispatch(_settings()) is True
    rows = _recipients_for(db_engine, tenant_id, campaign_id)
    first = rows[contacts["carol"]]
    assert first["eligibility"] == "suppressed" and first["reason_code"] == "consent_missing"
    assert first["message_id"] is None
    keep_message = rows[contacts["keep"]]["message_id"]
    assert keep_message is not None
    assert len(_campaign_messages(db_engine, tenant_id, campaign_id)) == 1

    for _ in range(2):
        _force_job_ready(db_engine, tenant_id, campaign_id)
        # 真的再次领取并跑了一批（Job 仍 retrying），不是领不到的空转。
        assert dispatch.process_next_dispatch(_settings()) is True
        after = _recipients_for(db_engine, tenant_id, campaign_id)
        assert after[contacts["carol"]]["eligibility"] == "suppressed"
        assert after[contacts["carol"]]["version"] == first["version"]
        assert after[contacts["carol"]]["message_id"] is None
        assert after[contacts["keep"]]["message_id"] == keep_message
        assert len(_campaign_messages(db_engine, tenant_id, campaign_id)) == 1
    assert _tenant_scalar(db_engine, "quota_reservations", tenant_id) == 0

    with db_engine.connect() as connection:
        eligible_left = connection.execute(
            text(
                "SELECT COUNT(*) FROM campaign_recipients "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND campaign_id=UNHEX(REPLACE(:campaign,'-','')) "
                "AND eligibility='eligible' AND message_id IS NULL"
            ),
            {"tenant": tenant_id, "campaign": campaign_id},
        ).scalar_one()
    assert eligible_left == 0

    print(
        "PROBE no_rematerialize reclaims=2 messages=1 suppressed_rows=1 eligible_left=0 "
        f"recipient_version_stable={first['version']} suppressed_stays_suppressed=True"
    )


# ---------------------------------------------------------------- 必测 5 边界


def test_erased_contact_after_validation_is_contact_suppressed(
    client, db_engine, campaign_setup
):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    tag = f"qa1102b-erased-{uuid.uuid4().hex[:8]}"
    _prepare_template(db_engine, setup)
    _seed_bucket(db_engine, tenant_id)
    contacts = _seed_contacts(
        db_engine,
        tenant_id,
        tag=tag,
        specs=[
            {
                "key": "dave",
                "display_name": "Dave",
                "consents": [("grant", _now() - timedelta(minutes=10))],
            }
        ],
    )
    _actor, campaign, _token, _view = _ready_campaign(client, setup, tag=tag)
    campaign_id = campaign["id"]
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE contacts SET erased_at=UTC_TIMESTAMP(6) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": contacts["dave"]},
        )

    assert dispatch.process_next_dispatch(_settings()) is True

    row = _recipients_for(db_engine, tenant_id, campaign_id)[contacts["dave"]]
    assert row["eligibility"] == "suppressed"
    assert row["reason_code"] == "contact_suppressed"
    assert row["message_id"] is None
    assert _campaign_messages(db_engine, tenant_id, campaign_id) == []

    print(
        "PROBE erased_after_validate recipient=suppressed reason=contact_suppressed "
        "messages=0"
    )


def test_future_grant_is_not_effective_so_latest_withdraw_wins(
    client, db_engine, campaign_setup
):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    tag = f"qa1102b-future-{uuid.uuid4().hex[:8]}"
    _prepare_template(db_engine, setup)
    _seed_bucket(db_engine, tenant_id)
    now = _now()
    contacts = _seed_contacts(
        db_engine,
        tenant_id,
        tag=tag,
        specs=[
            {
                "key": "erin",
                "display_name": "Erin",
                "consents": [
                    ("withdraw", now - timedelta(minutes=10)),
                    # 未来 grant：按倒序会排在 withdraw 前，但 occurred_at>now 不生效。
                    ("grant", now + timedelta(hours=1)),
                ],
            },
            {
                # 让验证仍有 eligible 行，活动才能排期并走真实派发链路。
                "key": "frank",
                "display_name": "Frank",
                "consents": [("grant", now - timedelta(minutes=10))],
            },
        ],
    )
    actor = setup["switch"](setup["editor"])
    campaign = _create_campaign(client, actor, setup, tag=tag)
    campaign_id = campaign["id"]
    view, _job = _validate(client, actor, campaign)

    # AC11.01B-A：验证期即按最新生效事件判 suppressed，不依赖派发兜底。
    before = _recipients_for(db_engine, tenant_id, campaign_id)[contacts["erin"]]
    assert before["eligibility"] == "suppressed", before
    assert before["reason_code"] == "contact_suppressed"
    assert before["message_id"] is None
    assert view["eligible_count"] == 1
    assert view["suppressed_count"] == 1
    assert view["errors"] == []
    assert _campaign_messages(db_engine, tenant_id, campaign_id) == []

    scheduled = _schedule(client, actor, campaign, view["validation_token"])
    assert scheduled["status"] == "scheduled"
    assert dispatch.process_next_dispatch(_settings()) is True

    rows = _recipients_for(db_engine, tenant_id, campaign_id)
    assert rows[contacts["erin"]]["eligibility"] == "suppressed"
    assert rows[contacts["erin"]]["message_id"] is None
    messages = _campaign_messages(db_engine, tenant_id, campaign_id)
    assert len(messages) == 1
    assert rows[contacts["frank"]]["message_id"] == messages[0]["id"]
    # 未来 grant 仍留在库中，未被改写。
    with db_engine.connect() as connection:
        future_grants = connection.execute(
            text(
                "SELECT COUNT(*) FROM consent_events "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND contact_id=UNHEX(REPLACE(:contact,'-','')) "
                "AND action='grant' AND occurred_at > UTC_TIMESTAMP(6)"
            ),
            {"tenant": tenant_id, "contact": contacts["erin"]},
        ).scalar_one()
    assert future_grants == 1

    print(
        "PROBE future_grant validation_suppressed=True "
        "reason=contact_suppressed dispatch_only_other=True future_grant_kept=True"
    )


# ---------------------------------------------------------------- 必测 6 回归由目录级运行覆盖
# tests/integration/conversations 另行整套跑，见回执；本文件不重复。
