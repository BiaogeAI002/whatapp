"""AC11.01B-A 独立验收：validation 期营销同意只认 occurred_at<=now 的最新生效事件。

测试QA2 独立编写，不 import BE2 的 test_f11_01b_consent_window.py。
时点通过 monkeypatch 冻结 `validation._now`（产品为边界测试保留的单次取值入口）。
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.campaigns import validation
from app.modules.campaigns.models import CampaignRecipient
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.conversations.models import Contact

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _headers(actor: dict, *, version: int | None = None, key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _seed_contact(
    db_engine,
    tenant_id: str,
    *,
    events: list[tuple[str, datetime]],
    tag: str = "qa-consentwin",
) -> str:
    """建一个联系人 + 按给定 action/occurred_at 写同意事件。"""

    contact_id = str(uuid.uuid4())
    now = _now()
    with Session(db_engine) as session:
        session.add(
            Contact(
                tenant_id=tenant_id,
                id=contact_id,
                display_name="Window contact",
                phone_e164="+15550330001",
                suppressed=False,
                tags=[tag],
                source="qa-consentwin",
            )
        )
        session.commit()
    with db_engine.begin() as connection:
        for action, occurred_at in events:
            connection.execute(
                text(
                    "INSERT INTO consent_events "
                    "(tenant_id,id,created_at,updated_at,version,contact_id,channel,purpose,"
                    "action,source,evidence_ref,policy_version,occurred_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,UNHEX(REPLACE(:contact,'-','')),'whatsapp','marketing',"
                    ":action,'qa-consentwin','qa-consentwin-evidence','qa-consentwin-v1',"
                    ":occurred_at)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "contact": contact_id,
                    "action": action,
                    "occurred_at": occurred_at,
                },
            )
    return contact_id


def _create_campaign(client, actor: dict, setup: dict, contact_id: str) -> dict:
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": f"QA consent window {uuid.uuid4().hex[:8]}",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {"source": "recipient.display_name", "fallback": "customer"}
            },
            "recipient_filter": {"contact_ids": [contact_id]},
        },
        headers=_headers(actor, key=f"qa-consentwin-create-{uuid.uuid4()}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _validate(client, actor: dict, campaign: dict) -> dict:
    response = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            actor,
            version=campaign["version"],
            key=f"qa-consentwin-validate-{uuid.uuid4()}",
        ),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    assert process_next_campaign_validation() is True
    job = client.get(f"/api/v1/jobs/{job_id}", headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded", job
    view = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    assert view["campaign_id"] == campaign["id"]
    return view


def _recipient_row(db_engine, tenant_id: str, campaign_id: str, contact_id: str) -> dict:
    with Session(db_engine) as session:
        row = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == campaign_id,
                CampaignRecipient.contact_id == contact_id,
            )
        ).scalar_one()
        return {
            "eligibility": row.eligibility,
            "reason_code": row.reason_code,
            "message_id": row.message_id,
        }


def _run_validation_window(
    client,
    db_engine,
    setup,
    monkeypatch,
    *,
    events: list[tuple[str, datetime]],
    frozen: datetime,
) -> tuple[dict, dict]:
    """冻结 validation 时点，建活动 + 单人验证，返回 (validation_view, recipient_row)。"""

    monkeypatch.setattr(validation, "_now", lambda: frozen)
    tenant_id = setup["tenant"]["id"]
    contact_id = _seed_contact(db_engine, tenant_id, events=events)
    actor = setup["switch"](setup["editor"])
    campaign = _create_campaign(client, actor, setup, contact_id)
    view = _validate(client, actor, campaign)
    return view, _recipient_row(db_engine, tenant_id, campaign["id"], contact_id)


def test_future_grant_only_is_not_eligible(client, db_engine, campaign_setup, monkeypatch):
    frozen = _now()
    view, row = _run_validation_window(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[("grant", frozen + timedelta(hours=1))],
        frozen=frozen,
    )

    assert view["eligible_count"] == 0
    assert view["suppressed_count"] == 0
    assert [(error["code"], error["variables"]) for error in view["errors"]] == [
        ("CONSENT_MISSING", [])
    ]
    assert row["eligibility"] == "pending"
    assert row["reason_code"] == "consent_missing"
    assert row["message_id"] is None

    print(
        "PROBE future_grant_only eligible=0 suppressed=0 "
        f"error=CONSENT_MISSING recipient={row['eligibility']}/{row['reason_code']}"
    )


def test_withdraw_then_future_grant_is_suppressed_in_validation(
    client, db_engine, campaign_setup, monkeypatch
):
    frozen = _now()
    view, row = _run_validation_window(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[
            ("withdraw", frozen - timedelta(minutes=10)),
            ("grant", frozen + timedelta(hours=1)),
        ],
        frozen=frozen,
    )

    assert view["eligible_count"] == 0
    assert view["suppressed_count"] == 1
    assert view["errors"] == []
    assert row["eligibility"] == "suppressed"
    assert row["reason_code"] == "contact_suppressed"
    assert row["message_id"] is None

    print(
        "PROBE withdraw_then_future_grant eligible=0 suppressed=1 "
        "errors=0 recipient=suppressed/contact_suppressed message_id=None"
    )


def test_grant_exactly_at_now_is_eligible(client, db_engine, campaign_setup, monkeypatch):
    frozen = _now()
    view, row = _run_validation_window(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[("grant", frozen)],
        frozen=frozen,
    )

    assert view["eligible_count"] == 1
    assert view["suppressed_count"] == 0
    assert view["errors"] == []
    assert row["eligibility"] == "eligible"
    assert row["reason_code"] is None

    print("PROBE equal_boundary eligible=1 suppressed=0 recipient=eligible reason=None")


def test_latest_effective_grant_beats_earlier_withdraw(
    client, db_engine, campaign_setup, monkeypatch
):
    frozen = _now()
    view, row = _run_validation_window(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[
            ("withdraw", frozen - timedelta(minutes=20)),
            ("grant", frozen - timedelta(minutes=10)),
        ],
        frozen=frozen,
    )

    assert view["eligible_count"] == 1
    assert view["suppressed_count"] == 0
    assert row["eligibility"] == "eligible"

    print("PROBE grant_after_withdraw eligible=1 suppressed=0 recipient=eligible")


def test_future_withdraw_after_effective_grant_keeps_eligible(
    client, db_engine, campaign_setup, monkeypatch
):
    """未来事件整体不生效：未来 withdraw 不能把已生效 grant 变成 suppressed。"""

    frozen = _now()
    view, row = _run_validation_window(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[
            ("grant", frozen - timedelta(minutes=10)),
            ("withdraw", frozen + timedelta(hours=1)),
        ],
        frozen=frozen,
    )

    assert view["eligible_count"] == 1
    assert view["suppressed_count"] == 0
    assert row["eligibility"] == "eligible"

    print("PROBE future_withdraw eligible=1 suppressed=0 recipient=eligible")
