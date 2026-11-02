"""F10.01-C export request API."""

from sqlalchemy import text

from tests.integration.contact_imports.conftest import _seed_role

ORIGIN = {"Origin": "http://testserver"}
FIELDS = [
    "row_number",
    "disposition",
    "error_codes",
    "phone_masked",
    "display_name",
    "variables",
]


def _headers(actor: dict, key: str = "f1001c-export-create-0001") -> dict:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "Idempotency-Key": key,
    }


def _create(client, actor: dict, import_id: str, *, key: str = "f1001c-export-create-0001"):
    return client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_id},
            "fields": ["error_codes", "row_number", "phone_masked"],
        },
        headers=_headers(actor, key),
    )


def test_cancelled_export_detail_remains_readable(client, import_with_errors):
    setup = import_with_errors["setup"]
    actor = setup["switch"]("admin")
    _seed_role(
        setup["db_engine"], setup["tenant"]["id"],
        member_id=actor["member_id"], codes=("jobs.cancel",),
    )
    created = _create(client, actor, import_with_errors["id"])
    assert created.status_code == 202, created.text
    job = created.json()["data"]
    cancelled = client.post(
        f"/api/v1/jobs/{job['id']}/cancel",
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"], "If-Match": '"1"'},
    )
    assert cancelled.status_code == 200, cancelled.text
    response = client.get(
        f"/api/v1/exports/{job['resource']['id']}", headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "cancelled"


def test_export_create_requires_permission_csrf_and_idempotency(
    client,
    import_with_errors,
):
    actor = import_with_errors["actor"]
    client.cookies.clear()
    assert client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_with_errors["id"]},
        },
        headers={**ORIGIN, "Idempotency-Key": "f1001c-export-unauth"},
    ).status_code == 401

    denied = import_with_errors["setup"]["switch"]("no_permission")
    assert _create(client, denied, import_with_errors["id"]).status_code == 403

    actor = import_with_errors["setup"]["switch"]("admin")
    assert client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_with_errors["id"]},
        },
        headers={**ORIGIN, "Idempotency-Key": "f1001c-export-no-csrf"},
    ).status_code == 403
    assert client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_with_errors["id"]},
        },
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
    ).status_code == 400

    other = import_with_errors["setup"]["switch"]("other")
    hidden = _create(client, other, import_with_errors["id"], key="f1001c-export-other")
    assert hidden.status_code == 404


def test_export_create_is_idempotent_and_rejects_changed_fields(
    client,
    import_with_errors,
):
    actor = import_with_errors["setup"]["switch"]("admin")
    key = "f1001c-export-create-0002"
    first = _create(client, actor, import_with_errors["id"], key=key)
    replay = _create(client, actor, import_with_errors["id"], key=key)
    assert first.status_code == replay.status_code == 202
    assert first.json()["data"]["id"] == replay.json()["data"]["id"]
    assert first.json()["data"]["kind"] == "export_generate"
    assert first.json()["data"]["resource"]["type"] == "export"

    export_id = first.json()["data"]["resource"]["id"]
    detail = client.get(f"/api/v1/exports/{export_id}", headers=ORIGIN)
    assert detail.status_code == 200
    detail_data = detail.json()["data"]
    assert set(detail_data) == {
        "id",
        "dataset",
        "status",
        "file_id",
        "expires_at",
        "created_at",
        "version",
    }
    assert detail_data["dataset"] == "import_errors"
    assert detail_data["status"] == "pending"
    assert detail_data["file_id"] is None

    changed = client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_with_errors["id"]},
            "fields": ["display_name"],
        },
        headers=_headers(actor, key),
    )
    assert changed.status_code == 409

    with import_with_errors["setup"]["db_engine"].connect() as connection:
        stored_fields = connection.execute(
            text(
                "SELECT fields FROM export_jobs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_with_errors["setup"]["tenant"]["id"],
                "id": export_id,
            },
        ).scalar_one()
    assert '"row_number"' in stored_fields
    assert '"error_codes"' in stored_fields


def test_export_rejects_invalid_dataset_fields_and_import_state(
    client,
    import_with_errors,
):
    actor = import_with_errors["setup"]["switch"]("admin")
    bad_dataset = client.post(
        "/api/v1/exports",
        json={
            "dataset": "contacts",
            "filters": {"import_id": import_with_errors["id"]},
        },
        headers=_headers(actor, "f1001c-export-bad-dataset"),
    )
    assert bad_dataset.status_code == 422
    bad_field = client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_with_errors["id"]},
            "fields": ["phone_ciphertext"],
        },
        headers=_headers(actor, "f1001c-export-bad-field"),
    )
    assert bad_field.status_code == 422


def test_export_detail_is_tenant_scoped(client, import_with_errors):
    actor = import_with_errors["setup"]["switch"]("admin")
    created = _create(client, actor, import_with_errors["id"], key="f1001c-export-detail")
    export_id = created.json()["data"]["resource"]["id"]
    other = import_with_errors["setup"]["switch"]("other")
    assert client.get(
        f"/api/v1/exports/{export_id}",
        headers=ORIGIN,
    ).status_code == 404
    assert other["member_id"]


def test_export_requires_validated_import_with_error_rows(client, import_setup):
    admin = import_setup["switch"]("admin")
    validating = client.post(
        "/api/v1/contact-imports/manual",
        json={
            "rows": [{"phone": "bad"}],
            "default_region": "CN",
        },
        headers={**_headers(admin, "f1001c-validating-import"), "Origin": "http://testserver"},
    )
    validating_id = validating.json()["data"]["resource"]["id"]
    rejected = _create(
        client,
        admin,
        validating_id,
        key="f1001c-validating-export",
    )
    assert rejected.status_code == 409

    from app.workers.contact_import_worker import run_once as run_import_once

    assert run_import_once() is True
    accepted = _create(
        client,
        admin,
        validating_id,
        key="f1001c-validating-export-ready",
    )
    assert accepted.status_code == 202

    no_errors = client.post(
        "/api/v1/contact-imports/manual",
        json={
            "rows": [{"phone": "13900008888"}],
            "default_region": "CN",
        },
        headers={**_headers(admin, "f1001c-no-error-import"), "Origin": "http://testserver"},
    )
    no_errors_id = no_errors.json()["data"]["resource"]["id"]
    assert run_import_once() is True
    empty = _create(
        client,
        admin,
        no_errors_id,
        key="f1001c-no-error-export",
    )
    assert empty.status_code == 409
