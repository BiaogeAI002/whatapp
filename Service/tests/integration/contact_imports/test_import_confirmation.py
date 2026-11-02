"""F10.01A confirmation and idempotent contact apply."""

import pytest
from sqlalchemy import select, text

from app.workers.contact_import_worker import run_once

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _create(client, actor: dict, rows: list[dict], *, key: str) -> dict:
    response = client.post(
        "/api/v1/contact-imports/manual",
        json={"rows": rows, "default_region": "CN"},
        headers=_headers(actor, key=key),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _detail(client, import_id: str) -> dict:
    response = client.get(
        f"/api/v1/contact-imports/{import_id}",
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _ready_import(client, actor: dict, rows: list[dict], *, key: str) -> dict:
    job = _create(client, actor, rows, key=key)
    assert run_once(settings=client.app.state.settings) is True
    return _detail(client, job["resource"]["id"])


def _confirm(
    client,
    actor: dict,
    import_data: dict,
    *,
    key: str,
    if_match: str | None = None,
):
    headers = _headers(actor, key=key)
    if if_match is not None:
        headers["If-Match"] = if_match
    return client.post(
        f"/api/v1/contact-imports/{import_data['id']}/confirm",
        json={
            "source_hash": import_data["source_hash"],
            "config_hash": import_data["config_hash"],
        },
        headers=headers,
    )


@pytest.mark.parametrize("status", ["suspended", "expired", "archived"])
def test_apply_stops_when_tenant_is_no_longer_active(client, import_setup, status):
    from app import db
    from app.modules.conversations.models import Contact
    from app.modules.identity.models import JobRun, Tenant

    admin = import_setup["switch"]("admin")
    ready = _ready_import(
        client, admin, [{"phone": "13900002001"}], key="import-apply-tenant-ready",
    )
    response = _confirm(
        client, admin, ready, key="import-apply-tenant-confirm",
        if_match=f'"{ready["version"]}"',
    )
    assert response.status_code == 202, response.text
    tenant_id = import_setup["tenant"]["id"]
    with db.session() as session:
        tenant = session.get(Tenant, tenant_id)
        assert tenant is not None
        tenant.status = status
        session.commit()
    assert run_once(settings=client.app.state.settings) is True
    with db.session() as session:
        job = session.get(JobRun, (tenant_id, response.json()["data"]["id"]))
        assert job is not None and job.status == "failed"
        assert session.scalar(select(Contact.id).where(Contact.tenant_id == tenant_id)) is None


def test_confirm_requires_current_hashes_and_is_idempotent(client, import_setup):
    admin = import_setup["switch"]("admin")
    ready = _ready_import(
        client,
        admin,
        [{"phone": "13900002001"}],
        key="manual-confirm-ready",
    )

    missing = _confirm(client, admin, ready, key="manual-confirm-0001")
    assert missing.status_code == 428

    stale = _confirm(
        client,
        admin,
        ready,
        key="manual-confirm-0002",
        if_match='"1"',
    )
    assert stale.status_code == 409

    wrong_hash = client.post(
        f"/api/v1/contact-imports/{ready['id']}/confirm",
        json={
            "source_hash": "0" * 64,
            "config_hash": ready["config_hash"],
        },
        headers={
            **_headers(admin, key="manual-confirm-0003"),
            "If-Match": f'"{ready["version"]}"',
        },
    )
    assert wrong_hash.status_code == 409

    first = _confirm(
        client,
        admin,
        ready,
        key="manual-confirm-0004",
        if_match=f'"{ready["version"]}"',
    )
    replay = _confirm(
        client,
        admin,
        ready,
        key="manual-confirm-0004",
        if_match=f'"{ready["version"]}"',
    )
    assert first.status_code == replay.status_code == 202
    assert first.json()["data"]["id"] == replay.json()["data"]["id"]
    assert first.json()["data"]["kind"] == "contact_import_apply"
    assert _detail(client, ready["id"])["status"] == "processing"

    changed = client.post(
        f"/api/v1/contact-imports/{ready['id']}/confirm",
        json={
            "source_hash": "1" * 64,
            "config_hash": ready["config_hash"],
        },
        headers={
            **_headers(admin, key="manual-confirm-0004"),
            "If-Match": f'"{ready["version"]}"',
        },
    )
    assert changed.status_code == 409


def test_apply_permission_revocation_leaves_clean_failed_job(
    client,
    import_setup,
):
    admin = import_setup["switch"]("admin")
    ready = _ready_import(
        client,
        admin,
        [{"phone": "13900002991"}],
        key="manual-apply-revoked-ready",
    )
    confirmed = _confirm(
        client,
        admin,
        ready,
        key="manual-apply-revoked-confirm",
        if_match=f'"{ready["version"]}"',
    )
    assert confirmed.status_code == 202, confirmed.text
    job = confirmed.json()["data"]
    with import_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='contacts.import'"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "member": admin["member_id"],
            },
        )

    assert run_once(settings=client.app.state.settings) is True
    with import_setup["db_engine"].connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,error_code,lease_until,next_retry_at "
                "FROM job_runs WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "id": job["id"],
            },
        ).one()
    assert row.status == "failed"
    assert row.error_code == "IMPORT_PERMISSION_REVOKED"
    assert row.lease_until is None
    assert row.next_retry_at is None


def test_apply_creates_and_reuses_without_mutating_existing_contact(
    client,
    import_setup,
):
    admin = import_setup["switch"]("admin")
    existing_response = client.post(
        "/api/v1/contacts",
        json={
            "phone": "13900002101",
            "default_region": "CN",
            "display_name": "原始名称",
            "source": "manual",
            "tags": ["vip"],
        },
        headers=_headers(admin),
    )
    assert existing_response.status_code == 201
    existing_id = existing_response.json()["data"]["id"]
    opt_out = client.post(
        f"/api/v1/contacts/{existing_id}/opt-out",
        json={"channel": "whatsapp", "reason": "existing suppression"},
        headers=_headers(admin),
    )
    assert opt_out.status_code == 204

    ready = _ready_import(
        client,
        admin,
        [
            {"phone": "13900002101", "display_name": "导入不得覆盖"},
            {"phone": "13900002102", "display_name": "新联系人"},
        ],
        key="manual-apply-ready",
    )
    confirmed = _confirm(
        client,
        admin,
        ready,
        key="manual-apply-confirm",
        if_match=f'"{ready["version"]}"',
    )
    assert confirmed.status_code == 202, confirmed.text
    assert run_once(settings=client.app.state.settings) is True
    assert run_once(settings=client.app.state.settings) is False

    detail = _detail(client, ready["id"])
    assert detail["status"] == "completed"
    job = client.get(confirmed.json()["data"]["status_url"], headers=ORIGIN)
    assert job.status_code == 200
    assert job.json()["data"]["status"] == "succeeded"
    assert job.json()["data"]["succeeded"] == 2

    existing = client.get(f"/api/v1/contacts/{existing_id}", headers=ORIGIN)
    assert existing.status_code == 200
    assert existing.json()["data"]["display_name"] == "原始名称"
    assert existing.json()["data"]["tags"] == ["vip"]
    assert existing.json()["data"]["suppressed"] is True

    with import_setup["db_engine"].connect() as connection:
        new_contact = connection.execute(
            text(
                "SELECT id,display_name,source,suppressed FROM contacts "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND phone_e164='+8613900002102'"
            ),
            {"tenant": import_setup["tenant"]["id"]},
        ).one()
    assert new_contact.display_name == "新联系人"
    assert new_contact.source == "manual_import"
    assert new_contact.suppressed == 0


def test_confirm_rejects_unresolved_conflict(client, import_setup):
    admin = import_setup["switch"]("admin")
    ready = _ready_import(
        client,
        admin,
        [
            {"phone": "13900002201", "variables": {"first_name": "A"}},
            {"phone": "13900002201", "variables": {"first_name": "B"}},
        ],
        key="manual-conflict-confirm",
    )
    assert ready["counts"]["conflict"] == 1
    response = _confirm(
        client,
        admin,
        ready,
        key="manual-conflict-confirm-key",
        if_match=f'"{ready["version"]}"',
    )
    assert response.status_code == 409


def test_erased_existing_contact_becomes_row_error(client, import_setup):
    admin = import_setup["switch"]("admin")
    existing = client.post(
        "/api/v1/contacts",
        json={
            "phone": "13900002301",
            "default_region": "CN",
            "display_name": "待擦除",
            "source": "manual",
            "tags": [],
        },
        headers=_headers(admin),
    ).json()["data"]
    with import_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE contacts SET erased_at=UTC_TIMESTAMP(6) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "id": existing["id"],
            },
        )

    ready = _ready_import(
        client,
        admin,
        [{"phone": "13900002301"}],
        key="manual-erased-ready",
    )
    confirmed = _confirm(
        client,
        admin,
        ready,
        key="manual-erased-confirm",
        if_match=f'"{ready["version"]}"',
    )
    assert confirmed.status_code == 202
    assert run_once(settings=client.app.state.settings) is True

    detail = _detail(client, ready["id"])
    assert detail["status"] == "completed"
    assert detail["counts"]["error"] == 1
    assert detail["counts"]["valid"] == 0
    job = client.get(confirmed.json()["data"]["status_url"], headers=ORIGIN)
    assert job.json()["data"]["failed"] == 1
