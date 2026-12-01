"""AC11.01B-A: validation 期营销同意只认 occurred_at<=now 的最新生效事件。"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.campaigns import validation
from app.modules.campaigns.models import CampaignRecipient
from tests.integration.campaigns.test_f11_01a_api import (
    ORIGIN,
    _create_campaign,
    _run_campaign_validation,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_contact(db_engine, tenant_id: str, events: list[tuple[str, datetime]]) -> str:
    contact_id = str(uuid.uuid4())
    now = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO contacts "
                "(tenant_id,id,created_at,updated_at,version,phone_e164,display_name,"
                "tags,source,suppressed,erased_at) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":now,:now,1,:phone,'Window contact','[]','ac1101ba',0,NULL)"
            ),
            {
                "tenant": tenant_id,
                "id": contact_id,
                "now": now,
                "phone": f"+1555033{int(uuid.uuid4().hex[:4], 16):04d}",
            },
        )
        for action, occurred_at in events:
            connection.execute(
                text(
                    "INSERT INTO consent_events "
                    "(tenant_id,id,created_at,updated_at,version,contact_id,channel,"
                    "purpose,action,source,evidence_ref,policy_version,occurred_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,UNHEX(REPLACE(:contact,'-','')),'whatsapp','marketing',"
                    ":action,'ac1101ba','ac1101ba','test-policy',:occurred_at)"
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


def _run(
    client,
    db_engine,
    setup,
    monkeypatch,
    *,
    events: list[tuple[str, datetime]],
    frozen: datetime,
):
    monkeypatch.setattr(validation, "_now", lambda: frozen)
    tenant_id = setup["tenant"]["id"]
    contact_id = _seed_contact(db_engine, tenant_id, events)
    editor = setup["switch"](setup["editor"])
    campaign = _create_campaign(
        client,
        editor,
        setup,
        recipient_filter={"contact_ids": [contact_id]},
        variable_bindings={
            "first_name": {"source": "recipient.display_name", "fallback": "customer"}
        },
    ).json()["data"]
    job = _run_campaign_validation(
        client,
        editor,
        campaign,
        key=f"consent-window-{uuid.uuid4()}",
    )
    result = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    with Session(db_engine) as session:
        recipient = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == campaign["id"],
                CampaignRecipient.contact_id == contact_id,
            )
        ).scalar_one()
    return result, recipient


def test_future_grant_only_is_not_eligible(client, db_engine, campaign_setup, monkeypatch):
    frozen = _now()
    result, recipient = _run(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[("grant", frozen + timedelta(hours=1))],
        frozen=frozen,
    )

    assert result["eligible_count"] == 0
    assert [error["code"] for error in result["errors"]] == ["CONSENT_MISSING"]
    assert recipient.eligibility == "pending"
    assert recipient.reason_code == "consent_missing"


def test_withdraw_then_future_grant_is_suppressed_at_validation(
    client, db_engine, campaign_setup, monkeypatch
):
    frozen = _now()
    result, recipient = _run(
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

    assert result["eligible_count"] == 0
    assert result["suppressed_count"] == 1
    assert result["errors"] == []
    assert recipient.eligibility == "suppressed"
    assert recipient.reason_code == "contact_suppressed"


def test_grant_at_exact_now_counts(client, db_engine, campaign_setup, monkeypatch):
    frozen = _now()
    result, recipient = _run(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[("grant", frozen)],
        frozen=frozen,
    )

    assert result["eligible_count"] == 1
    assert result["errors"] == []
    assert recipient.eligibility == "eligible"


def test_latest_effective_grant_beats_earlier_withdraw(
    client, db_engine, campaign_setup, monkeypatch
):
    frozen = _now()
    result, recipient = _run(
        client,
        db_engine,
        campaign_setup,
        monkeypatch,
        events=[
            ("withdraw", frozen - timedelta(minutes=10)),
            ("grant", frozen - timedelta(minutes=1)),
        ],
        frozen=frozen,
    )

    assert result["eligible_count"] == 1
    assert result["errors"] == []
    assert recipient.eligibility == "eligible"
