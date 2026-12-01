"""AC11.02B 派发前逐收件人重验：跳过即终态，零 Message/policy/额度。"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.campaigns import dispatch
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import Contact, Message, MessagePolicyCheck, QuotaBucket

from tests.integration.campaigns.test_f11_02_dispatch import _seed_campaign, _settings


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _add_consent(
    db_engine,
    *,
    tenant_id: str,
    contact_id: str,
    action: str,
    occurred_at: datetime,
) -> None:
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=contact_id,
                channel="whatsapp",
                purpose="marketing",
                action=action,
                source="ac1102b",
                evidence_ref="ac1102b",
                policy_version="test-policy",
                occurred_at=occurred_at,
            )
        )
        session.commit()


def _campaign_messages(db_engine, tenant_id: str, campaign_id: str) -> list[Message]:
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


def _recipients(db_engine, tenant_id: str, campaign_id: str) -> dict[str, CampaignRecipient]:
    with Session(db_engine) as session:
        rows = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == campaign_id,
            )
        ).scalars()
        return {row.contact_id: row for row in rows}


def _rearm_job(db_engine, tenant_id: str, campaign_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET status='retrying', next_retry_at=UTC_TIMESTAMP(6), "
                "lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )


@pytest.mark.parametrize("field", ["suppressed", "erased_at"])
def test_dispatch_skips_suppressed_or_erased_contact(
    db_engine,
    campaign_setup,
    field,
):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        contact = session.get(Contact, (tenant_id, seeded["contact_id"]))
        assert contact is not None
        if field == "suppressed":
            contact.suppressed = True
        else:
            contact.erased_at = _now()
        session.commit()

    assert dispatch.process_next_dispatch(_settings()) is True

    assert _campaign_messages(db_engine, tenant_id, seeded["campaign_id"]) == []
    recipient = _recipients(db_engine, tenant_id, seeded["campaign_id"])[
        seeded["contact_id"]
    ]
    assert recipient.eligibility == "suppressed"
    assert recipient.reason_code == "contact_suppressed"
    assert recipient.message_id is None
    with Session(db_engine) as session:
        assert (
            session.execute(
                select(MessagePolicyCheck).where(
                    MessagePolicyCheck.tenant_id == tenant_id
                )
            ).first()
            is None
        )
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        assert (bucket.reserved, bucket.consumed) == (0, 0)


def test_repeated_dispatch_never_revives_suppressed_recipient(
    db_engine,
    campaign_setup,
):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    _add_consent(
        db_engine,
        tenant_id=tenant_id,
        contact_id=seeded["contact_id"],
        action="withdraw",
        occurred_at=_now(),
    )

    assert dispatch.process_next_dispatch(_settings()) is True
    first = _recipients(db_engine, tenant_id, seeded["campaign_id"])[
        seeded["contact_id"]
    ]
    assert first.eligibility == "suppressed"
    assert first.reason_code == "consent_missing"
    suppressed_version = first.version
    assert _campaign_messages(db_engine, tenant_id, seeded["campaign_id"]) == []

    # 重领/rearm：suppressed 不在 eligible+message_id IS NULL 的选择集里，行不再变。
    _rearm_job(db_engine, tenant_id, seeded["campaign_id"])
    assert dispatch.process_next_dispatch(_settings()) is True
    again = _recipients(db_engine, tenant_id, seeded["campaign_id"])[
        seeded["contact_id"]
    ]
    assert again.eligibility == "suppressed"
    assert again.reason_code == "consent_missing"
    assert again.version == suppressed_version
    assert again.message_id is None
    assert _campaign_messages(db_engine, tenant_id, seeded["campaign_id"]) == []


def test_mixed_batch_materializes_only_eligible_and_writes_message_id_once(
    db_engine,
    campaign_setup,
):
    setup = campaign_setup
    seeded = _seed_campaign(db_engine, setup, status="running")
    tenant_id = setup["tenant"]["id"]
    second_contact_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            Contact(
                tenant_id=tenant_id,
                id=second_contact_id,
                display_name="Second",
                phone_e164="8613800000002",
                suppressed=False,
                tags=[],
                source="synthetic",
            )
        )
        session.flush()
        session.add(
            ConsentEvent(
                tenant_id=tenant_id,
                id=str(uuid.uuid4()),
                contact_id=second_contact_id,
                channel="whatsapp",
                purpose="marketing",
                action="grant",
                source="ac1102b",
                evidence_ref="ac1102b",
                policy_version="test-policy",
                occurred_at=_now() - timedelta(hours=2),
            )
        )
        session.add(
            CampaignRecipient(
                tenant_id=tenant_id,
                campaign_id=seeded["campaign_id"],
                contact_id=second_contact_id,
                step=1,
                eligibility="eligible",
                variable_snapshot={"first_name": "Bob"},
                rendered_hash="b" * 64,
            )
        )
        session.commit()
    _add_consent(
        db_engine,
        tenant_id=tenant_id,
        contact_id=seeded["contact_id"],
        action="withdraw",
        occurred_at=_now(),
    )

    assert dispatch.process_next_dispatch(_settings()) is True
    messages = _campaign_messages(db_engine, tenant_id, seeded["campaign_id"])
    recipients = _recipients(db_engine, tenant_id, seeded["campaign_id"])
    assert len(messages) == 1
    assert recipients[seeded["contact_id"]].eligibility == "suppressed"
    assert recipients[seeded["contact_id"]].reason_code == "consent_missing"
    assert recipients[seeded["contact_id"]].message_id is None
    assert recipients[second_contact_id].message_id == messages[0].id

    # 重领不二次物化：suppressed 行不被选中，已物化行的 message_id 不重写。
    materialized_version = recipients[second_contact_id].version
    _rearm_job(db_engine, tenant_id, seeded["campaign_id"])
    assert dispatch.process_next_dispatch(_settings()) is True
    assert len(_campaign_messages(db_engine, tenant_id, seeded["campaign_id"])) == 1
    after = _recipients(db_engine, tenant_id, seeded["campaign_id"])
    assert after[seeded["contact_id"]].eligibility == "suppressed"
    assert after[seeded["contact_id"]].message_id is None
    assert after[second_contact_id].message_id == messages[0].id
    assert after[second_contact_id].version == materialized_version
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        assert campaign is not None
