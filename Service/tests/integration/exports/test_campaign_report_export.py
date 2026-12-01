"""F11.03-B 活动报告 CSV 导出（AC11.03-B）。

真实 HTTP + 真实 MySQL：导出复用 `POST /exports` 的 campaign_report 数据集，
行集必须与 `GET /campaigns/{id}/report`、`/recipients` 同一派生表达式。
"""

import csv
import io
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.contacts.service import mask_phone
from app.modules.conversations.models import Contact, Conversation, Message
from app.workers.export_worker import run_once

ORIGIN = {"Origin": "http://testserver"}
FIELDS = (
    "contact_display_name",
    "phone_masked",
    "step",
    "status",
    "reason_code",
    "occurred_at",
    "message_id",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _headers(actor: dict, key: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "Idempotency-Key": key,
    }


def _seed_campaign(
    db_engine,
    setup: dict,
    rows: list[dict],
) -> dict[str, str]:
    """造活动 + 联系人 + 收件人（+ 可选消息）；返回 campaign_id。"""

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
                name="F11.03-B export",
                locale="zh-CN",
                content={},
                audience={},
                variable_bindings={},
                config_hash="a" * 64,
                status="running",
            )
        )
        session.flush()
        for item in rows:
            contact_id = str(uuid.uuid4())
            session.add(
                Contact(
                    tenant_id=tenant_id,
                    id=contact_id,
                    phone_e164=item.get("phone"),
                    display_name=item.get("display_name"),
                    suppressed=item.get("suppressed", False),
                    tags=[],
                    source="synthetic",
                    erased_at=item.get("erased_at"),
                )
            )
            session.flush()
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
            session.flush()
            message_id = None
            message_status = item.get("message_status")
            occurred_at = now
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
                        policy_version="campaign-report-export-test-v1",
                        recipient_snapshot_ciphertext="test-recipient-snapshot",
                        intent_hash="c" * 64,
                        occurred_at=occurred_at,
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
        session.commit()
    return {"campaign_id": campaign_id}


def _create_export(client, actor: dict, *, key: str, campaign_id: str,
                   fields: list[str] | None = None, status: str | None = None,
                   extra: dict | None = None):
    body: dict = {
        "dataset": "campaign_report",
        "filters": {"campaign_id": campaign_id},
    }
    if status is not None:
        body["filters"]["status"] = status
    if fields is not None:
        body["fields"] = fields
    if extra:
        body.update(extra)
    return client.post(
        "/api/v1/exports",
        json=body,
        headers=_headers(actor, key),
    )


def _export_bytes(client, setup: dict, export_id: str) -> bytes:
    from pathlib import Path

    detail = client.get(f"/api/v1/exports/{export_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert data["status"] == "succeeded"
    with setup["db_engine"].connect() as connection:
        from sqlalchemy import text

        storage_key = connection.execute(
            text(
                "SELECT storage_key FROM files "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "id": data["file_id"]},
        ).scalar_one()
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    return path.read_bytes()


def _csv_rows(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = content.decode("utf-8-sig")
    reader = list(csv.DictReader(io.StringIO(text)))
    return (text.splitlines()[0].split(","), reader)


def test_campaign_report_csv_whitelist_and_derivation(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(
        db_engine,
        setup,
        [
            {
                "eligibility": "suppressed",
                "recipient_reason": "contact_suppressed",
                "phone": "+8613900010001",
                "display_name": "Alice",
            },
            {
                "eligibility": "pending",
                "recipient_reason": "consent_missing",
                "phone": "+8613900010002",
                "display_name": "Bob",
            },
            {
                "eligibility": "eligible",
                "message_status": "delivered",
                "phone": "+8613900010003",
                "display_name": "Carol",
            },
            {
                "eligibility": "eligible",
                "phone": "+8613900010004",
                "display_name": "Dave",
            },
            {
                "eligibility": "eligible",
                "message_status": "failed",
                "message_error_code": "PROVIDER_REJECTED",
                "phone": "+8613900010005",
                "display_name": "Erin",
            },
        ],
    )
    actor = setup["switch"](setup["editor"])
    created = _create_export(
        client, actor, key="campaign-report-basic", campaign_id=seed["campaign_id"]
    )
    assert created.status_code == 202, created.text
    export_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    header, rows = _csv_rows(_export_bytes(client, setup, export_id))
    assert header == list(FIELDS)
    assert len(rows) == 5
    by_status = {row["status"]: row for row in rows}
    assert set(by_status) == {"suppressed", "pending", "delivered", "queued", "failed"}

    suppressed = by_status["suppressed"]
    assert suppressed["reason_code"] == "contact_suppressed"
    assert suppressed["message_id"] == ""
    assert suppressed["contact_display_name"] == "Alice"
    assert suppressed["phone_masked"] == "'" + mask_phone("+8613900010001")

    pending = by_status["pending"]
    assert pending["reason_code"] == "consent_missing"
    assert pending["message_id"] == ""

    delivered = by_status["delivered"]
    assert delivered["occurred_at"] != ""
    assert delivered["reason_code"] == ""

    failed = by_status["failed"]
    assert failed["reason_code"] == "PROVIDER_REJECTED"

    text = "\n".join(
        [",".join(header)] + [",".join(row[field] for field in FIELDS) for row in rows]
    )
    assert "contact_id" not in header
    assert "+8613900010001" not in text
    assert "+8613900010003" not in text
    assert "test-recipient-snapshot" not in text
    assert "campaign_dispatch" not in text


def _delete_permission(db_engine, tenant_id: str, member_id: str, code: str) -> None:
    from sqlalchemy import text

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code=:code"
            ),
            {"tenant": tenant_id, "member": member_id, "code": code},
        )


def _job_row(db_engine, tenant_id: str, job_id: str):
    from sqlalchemy import text

    with db_engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT status,error_code,processed FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": job_id},
        ).one()


def test_campaign_report_export_scope_permissions_and_idempotency(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(
        db_engine,
        setup,
        [
            {
                "eligibility": "eligible",
                "message_status": "delivered",
                "phone": "+8613900020001",
                "display_name": "Ann",
            }
        ],
    )
    campaign_id = seed["campaign_id"]

    _delete_permission(
        db_engine, setup["tenant"]["id"], setup["reader"]["id"], "contacts.read"
    )
    reader = setup["switch"](setup["reader"])
    denied = _create_export(
        client, reader, key="campaign-report-no-contacts-read", campaign_id=campaign_id
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    editor = setup["switch"](setup["editor"])
    invalid = _create_export(
        client,
        editor,
        key="campaign-report-full-phone",
        campaign_id=campaign_id,
        extra={"include_full_phone": True},
    )
    assert invalid.status_code == 422

    unknown = _create_export(
        client, editor, key="campaign-report-unknown", campaign_id=str(uuid.uuid4())
    )
    assert unknown.status_code == 404

    other = setup["switch"](setup["other_editor"])
    cross = _create_export(
        client, other, key="campaign-report-cross-tenant", campaign_id=campaign_id
    )
    assert cross.status_code == 404

    editor = setup["switch"](setup["editor"])
    first = _create_export(
        client, editor, key="campaign-report-idem", campaign_id=campaign_id
    )
    second = _create_export(
        client, editor, key="campaign-report-idem", campaign_id=campaign_id
    )
    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    assert first.json()["data"]["id"] == second.json()["data"]["id"]
    from sqlalchemy import text

    with db_engine.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM export_jobs "
                    "WHERE dataset='campaign_report'"
                )
            ).scalar_one()
            == 1
        )


def test_campaign_report_export_buckets_match_report_and_ordering(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(
        db_engine,
        setup,
        [
            {"eligibility": "pending", "recipient_reason": "consent_missing",
             "display_name": "Pending"},
            {"eligibility": "suppressed", "recipient_reason": "contact_suppressed",
             "display_name": "Suppressed"},
            {"eligibility": "eligible", "message_status": "queued",
             "display_name": "Queued"},
            {"eligibility": "eligible", "message_status": "delivered",
             "display_name": "Delivered"},
            {"eligibility": "eligible", "message_status": "read",
             "display_name": "Read"},
            {"eligibility": "eligible", "message_status": "failed",
             "message_error_code": "PROVIDER_REJECTED", "display_name": "Failed"},
            {"eligibility": "eligible", "message_status": "unknown",
             "display_name": "Unknown"},
            {"eligibility": "eligible", "message_status": "cancelled",
             "recipient_reason": "campaign_cancelled", "display_name": "Cancelled"},
        ],
    )
    campaign_id = seed["campaign_id"]
    editor = setup["switch"](setup["editor"])
    created = _create_export(
        client, editor, key="campaign-report-buckets", campaign_id=campaign_id
    )
    assert created.status_code == 202, created.text
    export_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    _, rows = _csv_rows(_export_bytes(client, setup, export_id))
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1

    report = client.get(f"/api/v1/campaigns/{campaign_id}/report", headers=ORIGIN)
    assert report.status_code == 200, report.text
    report_counts = report.json()["data"]["counts"]
    for bucket in (
        "pending",
        "suppressed",
        "queued",
        "submitting",
        "retry_wait",
        "accepted",
        "delivered",
        "read",
        "failed",
        "unknown",
        "cancelled",
    ):
        assert counts.get(bucket, 0) == report_counts[bucket], bucket

    from sqlalchemy import text

    with db_engine.connect() as connection:
        expected = list(
            connection.execute(
                text(
                    "SELECT c.display_name FROM campaign_recipients cr "
                    "JOIN contacts c ON c.tenant_id=cr.tenant_id "
                    "AND c.id=cr.contact_id "
                    "WHERE cr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND cr.campaign_id=UNHEX(REPLACE(:id,'-','')) "
                    "ORDER BY cr.contact_id, cr.step"
                ),
                {"tenant": setup["tenant"]["id"], "id": campaign_id},
            ).scalars()
        )
    assert [row["contact_display_name"] for row in rows] == expected

    filtered = _create_export(
        client,
        editor,
        key="campaign-report-delivered",
        campaign_id=campaign_id,
        status="delivered",
    )
    assert filtered.status_code == 202, filtered.text
    filtered_id = filtered.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True
    _, filtered_rows = _csv_rows(_export_bytes(client, setup, filtered_id))
    assert len(filtered_rows) == report_counts["delivered"]
    assert {row["status"] for row in filtered_rows} == {"delivered"}


def test_campaign_report_export_erased_contact_and_empty_campaign(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    erased_at = _now()
    seed = _seed_campaign(
        db_engine,
        setup,
        [
            {
                "eligibility": "eligible",
                "message_status": "read",
                "display_name": None,
                "phone": None,
                "erased_at": erased_at,
            }
        ],
    )
    editor = setup["switch"](setup["editor"])
    created = _create_export(
        client, editor, key="campaign-report-erased", campaign_id=seed["campaign_id"]
    )
    assert created.status_code == 202, created.text
    export_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True
    header, rows = _csv_rows(_export_bytes(client, setup, export_id))
    assert header == list(FIELDS)
    assert len(rows) == 1
    assert rows[0]["status"] == "read"
    assert rows[0]["contact_display_name"] == ""
    assert rows[0]["phone_masked"] == ""

    empty_seed = _seed_campaign(db_engine, setup, [])
    empty = _create_export(
        client, editor, key="campaign-report-empty", campaign_id=empty_seed["campaign_id"]
    )
    assert empty.status_code == 202, empty.text
    empty_id = empty.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True
    content = _export_bytes(client, setup, empty_id)
    text = content.decode("utf-8-sig")
    assert text == ",".join(FIELDS) + "\n"


def test_campaign_report_export_permission_revoked_at_generation_and_ticket(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(
        db_engine,
        setup,
        [
            {
                "eligibility": "eligible",
                "message_status": "delivered",
                "phone": "+8613900030001",
                "display_name": "Ann",
            }
        ],
    )
    editor = setup["switch"](setup["editor"])
    created = _create_export(
        client, editor, key="campaign-report-revoked", campaign_id=seed["campaign_id"]
    )
    assert created.status_code == 202, created.text
    job_id = created.json()["data"]["id"]

    _delete_permission(
        db_engine, setup["tenant"]["id"], setup["editor"]["id"], "contacts.read"
    )
    assert run_once(settings=client.app.state.settings) is True
    job = _job_row(db_engine, setup["tenant"]["id"], job_id)
    assert job.status == "failed"
    assert job.error_code == "EXPORT_PERMISSION_REVOKED"


def test_campaign_report_export_ticket_rechecks_permission_and_expiry(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(
        db_engine,
        setup,
        [
            {
                "eligibility": "eligible",
                "message_status": "delivered",
                "phone": "+8613900040001",
                "display_name": "Ann",
            }
        ],
    )
    editor = setup["switch"](setup["editor"])
    created = _create_export(
        client, editor, key="campaign-report-ticket", campaign_id=seed["campaign_id"]
    )
    assert created.status_code == 202, created.text
    export_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    _delete_permission(
        db_engine, setup["tenant"]["id"], setup["editor"]["id"], "contacts.read"
    )
    denied = client.post(
        f"/api/v1/exports/{export_id}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": editor["csrf"]},
    )
    assert denied.status_code == 403, denied.text

    restore_permissions = setup["switch"](setup["editor"])
    from sqlalchemy import text

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE export_jobs SET expires_at=DATE_SUB(UTC_TIMESTAMP(6), "
                "INTERVAL 1 MINUTE) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "id": export_id},
        )
    expired = client.post(
        f"/api/v1/exports/{export_id}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": restore_permissions["csrf"]},
    )
    assert expired.status_code == 410, expired.text


def _seed_bulk_recipients(db_engine, setup: dict, campaign_id: str, count: int) -> None:
    now = _now()
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        contacts = []
        recipients = []
        for _ in range(count):
            contact_id = str(uuid.uuid4())
            contacts.append(
                {
                    "tenant_id": tenant_id,
                    "id": contact_id,
                    "created_at": now,
                    "updated_at": now,
                    "version": 1,
                    "phone_e164": None,
                    "display_name": "bulk",
                    "tags": [],
                    "source": "synthetic",
                    "suppressed": False,
                    "erased_at": None,
                }
            )
            recipients.append(
                {
                    "tenant_id": tenant_id,
                    "id": str(uuid.uuid4()),
                    "created_at": now,
                    "updated_at": now,
                    "version": 1,
                    "campaign_id": campaign_id,
                    "contact_id": contact_id,
                    "step": 1,
                    "message_id": None,
                    "eligibility": "eligible",
                    "reason_code": None,
                    "variable_snapshot": {},
                    "source_row_id": None,
                    "rendered_hash": "d" * 64,
                }
            )
        session.execute(Contact.__table__.insert(), contacts)
        session.execute(CampaignRecipient.__table__.insert(), recipients)
        session.commit()


def test_campaign_report_export_rejects_over_limit_at_creation(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(db_engine, setup, [])
    _seed_bulk_recipients(db_engine, setup, seed["campaign_id"], 10_001)
    editor = setup["switch"](setup["editor"])
    rejected = _create_export(
        client, editor, key="campaign-report-over-limit", campaign_id=seed["campaign_id"]
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["error"]["code"] == "EXPORT_ROW_LIMIT"
    from sqlalchemy import text

    with db_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM export_jobs WHERE dataset='campaign_report'")
            ).scalar_one()
            == 0
        )


def test_campaign_report_export_fails_when_rows_grow_during_generation(
    client, make_campaign_setup, db_engine
):
    setup = make_campaign_setup()
    setup["db_engine"] = db_engine
    seed = _seed_campaign(db_engine, setup, [])
    _seed_bulk_recipients(db_engine, setup, seed["campaign_id"], 10_000)
    editor = setup["switch"](setup["editor"])
    created = _create_export(
        client, editor, key="campaign-report-grow", campaign_id=seed["campaign_id"]
    )
    assert created.status_code == 202, created.text
    job_id = created.json()["data"]["id"]
    _seed_bulk_recipients(db_engine, setup, seed["campaign_id"], 1)

    assert run_once(settings=client.app.state.settings) is True
    job = _job_row(db_engine, setup["tenant"]["id"], job_id)
    assert job.status == "failed"
    assert job.error_code == "EXPORT_GENERATION_FAILED"
