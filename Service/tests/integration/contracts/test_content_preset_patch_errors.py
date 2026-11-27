"""Runtime status and error-code contract for ordinary content preset edits."""

import pytest

from tests.integration.campaigns import conftest as campaign_fixtures

ORIGIN = campaign_fixtures.ORIGIN
make_campaign_editor_setup = campaign_fixtures.make_campaign_setup


@pytest.mark.parametrize(
    ("name", "condition", "status", "code"),
    [
        ("", "current", 422, "VALIDATION_FAILED"),
        ("Renamed", "stale", 409, "VERSION_CONFLICT"),
        ("Renamed", "missing", 428, "PRECONDITION_REQUIRED"),
    ],
    ids=["empty-name", "stale-version", "missing-if-match"],
)
def test_patch_rejection_preserves_last_accepted_edit(
    client, make_campaign_editor_setup, name, condition, status, code
):
    setup = make_campaign_editor_setup()
    editor = setup["switch"](setup["editor"])
    headers = {**ORIGIN, "X-CSRF-Token": editor["csrf"]}
    created = client.post(
        "/api/v1/content-presets",
        headers=headers,
        json={"name": "Draft", "body": "Hello", "locale": "en"},
    )
    assert created.status_code == 201, created.text
    preset = created.json()["data"]
    url = f"/api/v1/content-presets/{preset['id']}"
    original = f'"{preset["version"]}"'
    accepted = client.patch(
        url, json={"name": "Published"}, headers={**headers, "If-Match": original}
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["data"]["name"] == "Published"
    current = accepted.headers["ETag"]
    assert current != original

    conditions = {"current": {"If-Match": current}, "stale": {"If-Match": original}, "missing": {}}
    rejected = client.patch(url, json={"name": name}, headers={**headers, **conditions[condition]})
    assert rejected.status_code == status, rejected.text
    assert rejected.json()["error"]["code"] == code
    persisted = client.get(url, headers=ORIGIN)
    assert persisted.status_code == 200, persisted.text
    assert persisted.json()["data"] == accepted.json()["data"]
