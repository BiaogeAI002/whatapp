"""F10.01A manual import creation and versioned read contracts."""

from sqlalchemy import text

ORIGIN = {"Origin": "http://testserver"}

VALID_BODY = {
    "rows": [
        {
            "phone": "13900001234",
            "display_name": "客户 A",
            "variables": {"first_name": "A"},
        },
        {"phone": "not-a-phone"},
    ],
    "default_region": "CN",
}


def _headers(actor: dict, *, idempotency_key: str = "manual-create-0001") -> dict:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "Idempotency-Key": idempotency_key,
    }


def test_create_manual_import_persists_snapshot_and_validation_job(
    client,
    import_setup,
):
    client.cookies.clear()
    assert client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers={**ORIGIN, "Idempotency-Key": "manual-create-unauth"},
    ).status_code == 401

    denied = import_setup["switch"]("no_permission")
    assert client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers=_headers(denied, idempotency_key="manual-create-denied"),
    ).status_code == 403

    admin = import_setup["switch"]("admin")
    assert client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers={**ORIGIN, "Idempotency-Key": "manual-create-no-csrf"},
    ).status_code == 403

    created = client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers=_headers(admin),
    )
    assert created.status_code == 202, created.text
    job = created.json()["data"]
    assert job["kind"] == "contact_import_validate"
    assert job["status"] == "pending"
    assert job["resource"]["type"] == "contact_import"
    assert job["resource"]["url"] == (
        f"/api/v1/contact-imports/{job['resource']['id']}"
    )

    detail = client.get(job["resource"]["url"], headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    assert detail.headers["ETag"] == '"1"'
    data = detail.json()["data"]
    assert data["source_kind"] == "manual"
    assert data["status"] == "validating"
    assert data["counts"]["total"] == 2
    assert data["counts"]["error"] == 1
    assert data["validation_job_id"] == job["id"]
    assert data["processing_job_id"] is None

    with import_setup["db_engine"].connect() as connection:
        rows = connection.execute(
            text(
                    "SELECT `row_number`,disposition,phone_ciphertext "
                "FROM contact_import_rows WHERE import_id=UNHEX(REPLACE(:id,'-','')) "
                    "ORDER BY `row_number`"
            ),
            {"id": data["id"]},
        ).all()
    assert [row.disposition for row in rows] == ["valid", "error"]
    assert rows[0].phone_ciphertext and not rows[0].phone_ciphertext.startswith("+")
    assert rows[1].phone_ciphertext is None


def test_create_is_idempotent_and_rejects_changed_payload(client, import_setup):
    admin = import_setup["switch"]("admin")
    first = client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers=_headers(admin),
    )
    replay = client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers=_headers(admin),
    )
    assert first.status_code == replay.status_code == 202
    assert first.json()["data"]["id"] == replay.json()["data"]["id"]

    changed = client.post(
        "/api/v1/contact-imports/manual",
        json={"rows": [{"phone": "13900001235"}]},
        headers=_headers(admin),
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "STATE_CONFLICT"


def test_rows_mask_phone_without_pii_and_paginate_by_opaque_cursor(
    client,
    import_setup,
):
    admin = import_setup["switch"]("admin")
    created = client.post(
        "/api/v1/contact-imports/manual",
        json={
            "rows": [
                {"phone": "13900002221"},
                {"phone": "13900002222"},
                {"phone": "13900002223"},
            ],
            "default_region": "CN",
        },
        headers=_headers(admin, idempotency_key="manual-create-cursor"),
    )
    import_id = created.json()["data"]["resource"]["id"]

    reader = import_setup["switch"]("reader")
    first = client.get(
        f"/api/v1/contact-imports/{import_id}/rows?limit=2",
        headers=ORIGIN,
    )
    assert first.status_code == 200, first.text
    assert len(first.json()["data"]) == 2
    assert first.json()["data"][0]["phone"].startswith("+86****")
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    second = client.get(
        f"/api/v1/contact-imports/{import_id}/rows?limit=2&cursor={cursor}",
        headers=ORIGIN,
    )
    assert second.status_code == 200
    assert len(second.json()["data"]) == 1
    assert second.json()["page"]["next_cursor"] is None
    assert reader["member_id"]

    admin = import_setup["switch"]("admin")
    full = client.get(
        f"/api/v1/contact-imports/{import_id}/rows?limit=1",
        headers=ORIGIN,
    )
    assert full.json()["data"][0]["phone"] == "+8613900002221"


def test_cross_tenant_import_detail_and_rows_are_404(client, import_setup):
    admin = import_setup["switch"]("admin")
    created = client.post(
        "/api/v1/contact-imports/manual",
        json={"rows": [{"phone": "13900003331"}], "default_region": "CN"},
        headers=_headers(admin, idempotency_key="manual-create-tenant"),
    )
    import_id = created.json()["data"]["resource"]["id"]

    other = import_setup["switch"]("other")
    assert client.get(
        f"/api/v1/contact-imports/{import_id}",
        headers=ORIGIN,
    ).status_code == 404
    assert client.get(
        f"/api/v1/contact-imports/{import_id}/rows",
        headers=ORIGIN,
    ).status_code == 404
    assert other["member_id"]
