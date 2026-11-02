"""F10.03-A bounded contact export creation and filters."""

from sqlalchemy import text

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
    key: str,
    include_full_phone: bool = False,
    filters: dict | None = None,
):
    return client.post(
        "/api/v1/exports",
        json={
            "dataset": "contacts",
            "filters": filters or {},
            "include_full_phone": include_full_phone,
            "fields": [
                "contact_id",
                "phone",
                "phone_masked",
                "display_name",
                "tags",
                "source",
                "suppressed",
                "version",
                "created_at",
            ],
        },
        headers=_headers(actor, key),
    )


def test_contact_export_permissions_and_idempotency(
    client,
    contact_setup,
):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    _create_contact(
        client,
        admin,
        phone="13900010001",
        display_name="Alice",
        source="manual",
        tags=["vip"],
    )
    _create_contact(
        client,
        admin,
        phone="13900010002",
        display_name="Bob",
        source="csv",
        tags=["lead"],
    )

    denied = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    assert _create_export(
        client,
        denied,
        key="contact-export-denied",
    ).status_code == 403

    masked = contact_setup["switch"](contact_setup["actors"]["masked"])
    full_denied = _create_export(
        client,
        masked,
        key="contact-export-pii-denied",
        include_full_phone=True,
    )
    assert full_denied.status_code == 403
    assert full_denied.json()["error"]["code"] == "FORBIDDEN"

    created = _create_export(
        client,
        masked,
        key="contact-export-masked",
        filters={"tag": "vip", "source": "manual", "suppressed": False},
    )
    replay = _create_export(
        client,
        masked,
        key="contact-export-masked",
        filters={"source": "manual", "tag": "vip", "suppressed": False},
    )
    assert created.status_code == replay.status_code == 202
    assert created.json()["data"]["id"] == replay.json()["data"]["id"]
    assert created.json()["data"]["resource"]["type"] == "export"

    export_id = created.json()["data"]["resource"]["id"]
    with contact_setup["db_engine"].connect() as connection:
        filters = connection.execute(
            text(
                "SELECT filters,fields FROM export_jobs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "id": export_id,
            },
        ).one()
    assert '"tag": "vip"' in filters.filters
    assert '"source": "manual"' in filters.filters
    assert '"suppressed": false' in filters.filters
    assert '"include_full_phone": false' in filters.filters
    assert '"contact_id"' in filters.fields

    changed = _create_export(
        client,
        masked,
        key="contact-export-masked",
        filters={"tag": "lead"},
    )
    assert changed.status_code == 409

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    full = _create_export(
        client,
        admin,
        key="contact-export-full",
        include_full_phone=True,
    )
    assert full.status_code == 202


def test_contact_export_rejects_unknown_fields_and_other_tenant_detail(
    client,
    contact_setup,
):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    invalid = client.post(
        "/api/v1/exports",
        json={
            "dataset": "contacts",
            "filters": {},
            "include_full_phone": False,
            "fields": ["phone_ciphertext"],
        },
        headers=_headers(admin, "contact-export-invalid-field"),
    )
    assert invalid.status_code == 422

    created = _create_export(
        client,
        admin,
        key="contact-export-detail",
    )
    export_id = created.json()["data"]["resource"]["id"]
    denied = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    assert denied["member_id"]
    assert client.get(
        f"/api/v1/exports/{export_id}",
        headers=ORIGIN,
    ).status_code == 403

    other = contact_setup["switch"](contact_setup["actors"]["other"])
    assert other["member_id"]
    hidden = client.get(f"/api/v1/exports/{export_id}", headers=ORIGIN)
    assert hidden.status_code == 404


def test_contact_export_reclaims_expired_idempotency_record(
    client,
    contact_setup,
):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    key = "contact-export-expired-idempotency"
    first = _create_export(client, admin, key=key)
    assert first.status_code == 202
    with contact_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records "
                "SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND actor_id=UNHEX(REPLACE(:member,'-','')) "
                "AND operation='export.create.contacts' AND `key`=:key"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "member": admin["member_id"],
                "key": key,
            },
        )

    replay = _create_export(client, admin, key=key)
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] != first.json()["data"]["id"]


def test_contact_export_replay_rejects_missing_export_record(
    client,
    contact_setup,
):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    key = "contact-export-stale-idempotency"
    created = _create_export(client, admin, key=key)
    assert created.status_code == 202
    export_id = created.json()["data"]["resource"]["id"]
    with contact_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE FROM export_jobs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": contact_setup["tenant"]["id"],
                "id": export_id,
            },
        )

    replay = _create_export(client, admin, key=key)
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "STATE_CONFLICT"
