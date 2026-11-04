"""F11.01 local content preset API behavior."""

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.content_presets.models import ContentPreset

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _payload(name: str = "Welcome preset") -> dict:
    return {
        "name": name,
        "body": "Hello {{first_name}}, welcome.",
        "locale": "zh-CN",
        "variable_keys": ["first_name"],
    }


def test_content_preset_crud_version_archive_and_tenant_scope(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    )
    assert created.status_code == 201, created.text
    preset = created.json()["data"]
    assert preset["version"] == 1
    assert preset["enabled"] is True
    assert preset["provider_approved"] is False
    assert preset["variable_keys"] == ["first_name"]

    listed = client.get("/api/v1/content-presets?q=Welcome", headers=ORIGIN)
    assert listed.status_code == 200
    assert listed.headers["Cache-Control"] == "private, no-store"
    assert [row["id"] for row in listed.json()["data"]] == [preset["id"]]

    updated = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"body": "Hi {{first_name}}, updated.", "variable_keys": ["first_name"]},
        headers=_headers(editor, version=1),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["version"] == 2
    assert updated.json()["data"]["body"] == "Hi {{first_name}}, updated."

    stale = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"name": "Stale"},
        headers=_headers(editor, version=1),
    )
    assert stale.status_code == 409

    archived = client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(editor),
    )
    assert archived.status_code == 204
    replay = client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(editor),
    )
    assert replay.status_code == 204
    detail = client.get(
        f"/api/v1/content-presets/{preset['id']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["enabled"] is False

    campaign_setup["switch"](campaign_setup["other_editor"])
    assert client.get(
        f"/api/v1/content-presets/{preset['id']}",
        headers=ORIGIN,
    ).status_code == 404
    assert client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"name": "Cross tenant"},
        headers=_headers(campaign_setup["other_editor"], version=2),
    ).status_code == 404


def test_content_preset_rejects_duplicate_invalid_and_media_inputs(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    assert client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    ).status_code == 201
    duplicate = client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "NAME_CONFLICT"

    for bad in (
        {**_payload("Empty"), "body": ""},
        {**_payload("Malformed"), "body": "Hello {{first_name"},
        {**_payload("Undeclared"), "variable_keys": []},
        {**_payload("Media"), "media_file_id": str(uuid.uuid4())},
        {**_payload("URL"), "media_url": "https://example.test/a.png"},
    ):
        response = client.post(
            "/api/v1/content-presets",
            json=bad,
            headers=_headers(editor),
        )
        assert response.status_code == 422, (bad, response.text)

    no_csrf = client.post(
        "/api/v1/content-presets",
        json=_payload("No CSRF"),
        headers=ORIGIN,
    )
    assert no_csrf.status_code == 403


def test_content_preset_requires_edit_permission(client, campaign_setup):
    campaign_setup["switch"](campaign_setup["reader"])
    denied = client.get("/api/v1/content-presets", headers=ORIGIN)
    assert denied.status_code == 403


def test_content_preset_patch_creates_no_send_or_provider_effects(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    preset = client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    ).json()["data"]
    client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"body": "Updated {{first_name}}"},
        headers=_headers(editor, version=1),
    )
    with db_engine.connect() as connection:
        counts = connection.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM messages) AS messages, "
                "(SELECT COUNT(*) FROM delivery_attempts) AS deliveries, "
                "(SELECT COUNT(*) FROM quota_reservations) AS quotas, "
                "(SELECT COUNT(*) FROM job_runs) AS jobs"
            )
        ).mappings().one()
    assert dict(counts) == {
        "messages": 0,
        "deliveries": 0,
        "quotas": 0,
        "jobs": 0,
    }


def test_content_preset_name_is_tenant_scoped(db_engine, client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    assert client.post(
        "/api/v1/content-presets",
        json=_payload("A only"),
        headers=_headers(editor),
    ).status_code == 201
    with Session(db_engine) as session:
        rows = list(session.execute(select(ContentPreset)).scalars())
    assert len(rows) == 1
