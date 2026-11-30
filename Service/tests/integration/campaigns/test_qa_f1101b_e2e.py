"""QA AC F11.01-B 真实全链：validate → token → schedule → dispatch → 出网 → 重启不重发。"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.providers.base import ProviderSendResult
from app.modules.campaigns import dispatch
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations import outbound
from app.modules.conversations.models import Contact, Message, QuotaBucket
from app.modules.identity.models import JobRun

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _settings() -> Settings:
    return Settings(app_env="test")


class _MockAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def send_template(self, external_id, recipient, template):
        # 真实 provider 每条消息给唯一 external id；常量 id 会撞
        # uq_messages_tenant_connection_external_id，是 mock 的问题不是产品问题。
        self.calls.append((external_id, recipient))
        return ProviderSendResult(
            external_message_id=f"wamid.qa-f1101b-{len(self.calls)}", status="PENDING"
        )


def _headers(actor, *, version=None, key=None):
    result = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        result["If-Match"] = f'"{version}"'
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _prepare(db_engine, setup):
    tenant_id = setup["tenant"]["id"]
    editor = setup["editor"]
    now = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE message_templates SET body_schema=:schema "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "schema": json.dumps(
                    {
                        "variables": {"first_name": {"required": False}},
                        "send_v1": {
                            "category": "marketing",
                            "component": "body_text",
                            "parameters": [{"key": "first_name", "required": False}],
                        },
                    }
                ),
                "tenant": tenant_id,
                "id": setup["approved_template"],
            },
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,"
                "role_id,permission_code) VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:role,'-','')),"
                "'messages.send') "
                "ON DUPLICATE KEY UPDATE version=version"
            ),
            {"tenant": tenant_id, "id": str(uuid.uuid4()), "now": now, "role": editor["role_id"]},
        )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE provider_configs SET capabilities=:caps "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {
                "caps": json.dumps(
                    {
                        "messaging": "supported",
                        "send_media": "unverified",
                        "send_template": "supported",
                    }
                ),
                "tenant": tenant_id,
            },
        )
    with Session(db_engine) as session:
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
        for key in ("alice", "missing", "no_consent"):
            session.add(
                ConsentEvent(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    contact_id=setup["contacts"][key]["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="qa-f1101b",
                    evidence_ref="qa-f1101b",
                    policy_version="test-policy",
                    occurred_at=now - timedelta(minutes=5),
                )
            )
        session.commit()


def _create_campaign(client, setup):
    actor = setup["switch"](setup["editor"])
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": "QA F11.01-B chain",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {"source": "recipient.display_name", "fallback": "customer"}
            },
            "recipient_filter": {"tags": ["vip"]},
        },
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"], "Idempotency-Key": f"qa-f1101b-{uuid.uuid4()}"},
    )
    assert response.status_code == 201, response.text
    return actor, response.json()["data"]


def test_f1101b_full_chain(client, db_engine, campaign_setup):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    actor, campaign = _create_campaign(client, setup)
    campaign_id = campaign["id"]
    print(f"CREATE campaign={campaign_id} status={campaign['status']} version={campaign['version']}")

    validated = client.post(
        f"/api/v1/campaigns/{campaign_id}/validate",
        headers=_headers(actor, version=campaign["version"], key=f"qa-f1101b-val-{uuid.uuid4()}"),
    )
    print(f"VALIDATE_HTTP status={validated.status_code} job={validated.json().get('data', {}).get('id')}")
    assert validated.status_code == 202, validated.text
    job_id = validated.json()["data"]["id"]
    assert process_next_campaign_validation() is True

    job = client.get(f"/api/v1/jobs/{job_id}", headers=ORIGIN).json()["data"]
    print(f"VALIDATION_JOB status={job['status']} result={job['result_resource']['url']}")
    assert job["status"] == "succeeded", job
    validation_url = job["result_resource"]["url"]
    view = client.get(validation_url, headers=ORIGIN).json()["data"]
    print(
        f"VALIDATION eligible={view['eligible_count']} suppressed={view['suppressed_count']} "
        f"token_len={len(view['validation_token'])}"
    )
    assert view["eligible_count"] > 0
    import hashlib as _hashlib

    from app.modules.campaigns.models import CampaignValidation

    with Session(db_engine) as session:
        validation_row = session.get(CampaignValidation, (tenant_id, view["id"]))
        campaign_row = session.get(Campaign, (tenant_id, campaign_id))
        print(
            f"READY_DEBUG token_hash_match="
            f"{_hashlib.sha256(view['validation_token'].encode()).hexdigest() == validation_row.validation_token_hash} "
            f"errors={validation_row.errors} "
            f"v_match={validation_row.campaign_version == campaign_row.version} "
            f"hash_match={validation_row.config_hash == campaign_row.config_hash} "
            f"expired={validation_row.expires_at <= _now()}"
        )

    scheduled_at = (_now() - timedelta(minutes=1)).isoformat() + "Z"
    scheduled = client.post(
        f"/api/v1/campaigns/{campaign_id}/schedule",
        json={"validation_token": view["validation_token"], "scheduled_at": scheduled_at},
        headers=_headers(actor, version=campaign["version"]),
    )
    print(
        f"SCHEDULE_HTTP status={scheduled.status_code} "
        f"state={scheduled.json().get('data', {}).get('status')} "
        f"version={scheduled.json().get('data', {}).get('version')}"
    )
    assert scheduled.status_code == 200, scheduled.text
    assert scheduled.json()["data"]["status"] == "scheduled"
    assert scheduled.json()["data"]["version"] == campaign["version"] + 1

    with Session(db_engine) as session:
        jobs = list(
            session.execute(
                select(JobRun).where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.kind == "campaign_dispatch",
                    JobRun.resource_id == campaign_id,
                )
            ).scalars()
        )
    print(f"DISPATCH_JOBS count={len(jobs)} status={jobs[0].status}")
    assert len(jobs) == 1

    assert dispatch.process_next_dispatch(_settings()) is True
    with Session(db_engine) as session:
        rows = list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )
        recipients = list(
            session.execute(
                select(CampaignRecipient).where(
                    CampaignRecipient.tenant_id == tenant_id,
                    CampaignRecipient.campaign_id == campaign_id,
                )
            ).scalars()
        )
    print(
        f"DISPATCHED messages={len(rows)} status={rows[0].status} kind={rows[0].kind} "
        f"client_message_id={rows[0].client_message_id} recipient_msg_linked={sum(1 for r in recipients if r.message_id)}"
    )
    assert len(rows) == view["eligible_count"]
    assert all(row.status == "queued" and row.kind == "template" for row in rows)
    assert all(row.purpose == "marketing" for row in rows)
    client_ids = sorted(row.client_message_id for row in rows)
    assert client_ids == sorted(
        dispatch.client_message_id_for(
            tenant_id, campaign_id, setup["contacts"][key]["id"], 1
        )
        for key in ("alice", "missing", "no_consent")
    )

    from app.modules.conversations.message_secrets import (
        MessageSecretError,
        decrypt_template_snapshot,
    )

    with Session(db_engine) as session:
        probe = session.get(Message, (tenant_id, rows[0].id))
        for ctx in (
            f"message-template:{probe.id}",
            f"message-template:{probe.client_message_id}",
        ):
            try:
                decrypt_template_snapshot(
                    str(probe.variables_json), context=ctx, settings=_settings()
                )
                print(f"DECRYPT_PROBE ok context={ctx}")
            except MessageSecretError:
                print(f"DECRYPT_PROBE fail context={ctx}")

    adapter = _MockAdapter()
    for _ in range(6):
        if not outbound.process_next_outbound(settings=_settings(), adapter=adapter):
            break
    with Session(db_engine) as session:
        sent_rows = list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )
    print(
        f"OUTBOUND statuses={sorted(set(r.status for r in sent_rows))} "
        f"error_codes={sorted(set(str(r.error_code) for r in sent_rows))} "
        f"adapter_calls={len(adapter.calls)}"
    )
    assert all(row.status == "accepted" for row in sent_rows), [r.status for r in sent_rows]
    assert len(adapter.calls) == len(rows)

    # 重启不重发：把同一 Job 重新置回可领取，再驱动一次派发 worker。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET status='pending', next_retry_at=NOW(6), lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND resource_id=UNHEX(REPLACE(:id,'-','')) "
                "AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    dispatch.process_next_dispatch(_settings())
    with Session(db_engine) as session:
        replay = session.execute(
            select(Message.client_message_id, func.count())
            .where(
                Message.tenant_id == tenant_id,
                Message.business_basis_type == "campaign_dispatch",
                Message.business_basis_id == campaign_id,
            )
            .group_by(Message.client_message_id)
        ).all()
    print(f"RESTART_REPLAY per_client_id={[(cid, n) for cid, n in replay]} total={sum(n for _, n in replay)}")
    assert len(replay) == len(rows)
    assert all(count == 1 for _, count in replay)
