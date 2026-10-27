"""F10.03-A contact export worker and CSV safety."""

from pathlib import Path

import pytest
from sqlalchemy import text

from app.modules.exports import contact_export
from app.modules.exports.contact_export import list_contact_export_rows
from app.modules.exports.schemas import ContactsExportFilters
from app.modules.identity.services.common import ServiceError
from app.workers.export_worker import run_once

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, key: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "Idempotency-Key": key,
    }


def _create_contact(
    client,
    actor: dict,
    *,
    phone: str,
    display_name: str,
    source: str,
    tags: list[str],
) -> dict:
    response = client.post(
        "/api/v1/contacts",
        json={
            "phone": phone,
            "default_region": "CN",
            "display_name": display_name,
            "source": source,
            "tags": tags,
        },
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_export(
    client,
    actor: dict,
    *,
    include_full_phone: bool,
    filters: dict | None = None,
    key_suffix: str = "",
):
    return client.post(
        "/api/v1/exports",
        json={
            "dataset": "contacts",
            "filters": filters or {"tag": "vip"},
            "include_full_phone": include_full_phone,
        },
        headers=_headers(
            actor,
            (
                f"contact-export-worker-{int(include_full_phone)}"
                f"-{key_suffix}"
            ),
        ),
    )


def _prepare_contacts(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contacts = [
        _create_contact(
            client,
            admin,
            phone="13900010101",
            display_name="Alice",
            source="manual",
            tags=["vip"],
        ),
        _create_contact(
            client,
            admin,
            phone="13900010102",
            display_name="=SUM(1,1)",
            source="manual",
            tags=["vip"],
        ),
        _create_contact(
            client,
            admin,
            phone="13900010103",
            display_name="Erased",
            source="manual",
            tags=["vip"],
        ),
        _create_contact(
            client,
            admin,
            phone="13900010104",
            display_name="Not VIP",
            source="csv",
            tags=["lead"],
        ),
    ]
    with contact_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE contacts SET erased_at=UTC_TIMESTAMP(6),version=version+1 "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "id": contacts[2]["id"],
            },
        )
    return admin, contacts


def _export_content(
    client,
    contact_setup,
    export_id: str,
) -> tuple[dict, bytes]:
    detail = client.get(f"/api/v1/exports/{export_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    with contact_setup["db_engine"].connect() as connection:
        storage_key = connection.execute(
            text(
                "SELECT storage_key FROM files "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "id": data["file_id"],
            },
        ).scalar_one()
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    return data, path.read_bytes()


def test_masked_and_full_phone_exports_are_safe_and_bounded(
    client,
    contact_setup,
):
    _, _ = _prepare_contacts(client, contact_setup)

    masked_actor = contact_setup["switch"](contact_setup["actors"]["masked"])
    masked = _create_export(client, masked_actor, include_full_phone=False)
    assert masked.status_code == 202
    masked_id = masked.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    masked_detail, masked_content = _export_content(
        client,
        contact_setup,
        masked_id,
    )
    assert masked_detail["dataset"] == "contacts"
    masked_text = masked_content.decode("utf-8-sig")
    assert masked_content.startswith(b"\xef\xbb\xbf")
    assert masked_text.startswith("contact_id,phone,phone_masked")
    assert "'=SUM(1,1)" in masked_text
    assert "+8613900010101" not in masked_text
    assert "+8613900010102" not in masked_text
    assert "Erased" not in masked_text
    assert "Not VIP" not in masked_text
    assert masked_text.count("+86****0101") == 2

    full_actor = contact_setup["switch"](contact_setup["actors"]["admin"])
    full = _create_export(client, full_actor, include_full_phone=True)
    assert full.status_code == 202
    full_id = full.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    _, full_content = _export_content(client, contact_setup, full_id)
    full_text = full_content.decode("utf-8-sig")
    assert "+8613900010101" in full_text
    assert "+86****0101" in full_text
    assert "Erased" not in full_text
    assert "Not VIP" not in full_text


def test_worker_fails_when_contact_read_is_revoked(
    client,
    contact_setup,
):
    _, _ = _prepare_contacts(client, contact_setup)
    masked_actor = contact_setup["switch"](contact_setup["actors"]["masked"])
    created = _create_export(client, masked_actor, include_full_phone=False)
    job_id = created.json()["data"]["id"]

    with contact_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='contacts.read'"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "member": masked_actor["member_id"],
            },
        )
    assert run_once(settings=client.app.state.settings) is True

    with contact_setup["db_engine"].connect() as connection:
        job = connection.execute(
            text(
                "SELECT status,error_code FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "id": job_id,
            },
        ).one()
    assert job.status == "failed"
    assert job.error_code == "EXPORT_PERMISSION_REVOKED"


def test_worker_applies_exact_source_and_suppression_filters(
    client,
    contact_setup,
):
    _, _ = _prepare_contacts(client, contact_setup)
    actor = contact_setup["switch"](contact_setup["actors"]["masked"])
    created = _create_export(
        client,
        actor,
        include_full_phone=False,
        filters={"source": "manual", "suppressed": False},
        key_suffix="source-suppression",
    )
    assert created.status_code == 202, created.text
    export_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    _, content = _export_content(client, contact_setup, export_id)
    decoded = content.decode("utf-8-sig")
    assert "Alice" in decoded
    assert "=SUM(1,1)" in decoded
    assert "Not VIP" not in decoded
    assert "Erased Contact" not in decoded


def test_contact_query_covers_no_filters_and_row_limit(
    client,
    contact_setup,
    monkeypatch,
):
    _, _ = _prepare_contacts(client, contact_setup)
    rows = list_contact_export_rows(
        contact_setup["tenant"]["id"],
        ContactsExportFilters(),
        include_full_phone=False,
    )
    assert len(rows) == 3

    monkeypatch.setattr(contact_export, "MAX_CONTACT_EXPORT_ROWS", 0)
    with pytest.raises(ServiceError) as exc:
        list_contact_export_rows(
            contact_setup["tenant"]["id"],
            ContactsExportFilters(tag="vip"),
            include_full_phone=False,
        )
    assert exc.value.code == "EXPORT_ROW_LIMIT"
