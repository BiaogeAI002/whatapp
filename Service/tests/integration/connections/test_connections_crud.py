"""API05 provider config and connection CRUD behavior."""


_ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, key: str, **extra: str) -> dict[str, str]:
    return {
        **_ORIGIN,
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
        **extra,
    }


def _configure_evolution(client) -> None:
    settings = client.app.state.settings
    object.__setattr__(settings, "evolution_base_url", "http://evolution.test")
    object.__setattr__(settings, "evolution_api_key", "provider-secret")
    object.__setattr__(settings, "evolution_webhook_token", "webhook-secret")


def _create_provider_config(client, csrf: str) -> str:
    _configure_evolution(client)
    response = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers=_headers(csrf, "provider-create-123456"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


def test_provider_config_create_list_conflict_and_delete(client, seed_operator):
    _, csrf = seed_operator(
        codes=("connections.read", "connections.create", "connections.update")
    )
    provider_id = _create_provider_config(client, csrf)

    listed = client.get("/api/v1/provider-configs")
    assert listed.status_code == 200
    assert listed.json()["data"] == [
        {
            "id": provider_id,
            "name": "Evolution",
            "provider": "evolution",
            "enabled": True,
            "secret_configured": True,
            "capabilities": {"messaging": "unverified"},
        }
    ]

    duplicate = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers=_headers(csrf, "provider-create-duplicate"),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "STATE_CONFLICT"

    deleted = client.delete(
        f"/api/v1/provider-configs/{provider_id}",
        headers=_headers(csrf, "provider-delete-123456"),
    )
    assert deleted.status_code == 204
    assert client.get("/api/v1/provider-configs").json()["data"] == []


def test_connection_crud_is_tenant_scoped_and_uses_if_match(
    client, seed_operator
):
    _, csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
            "connections.revoke",
        )
    )
    provider_id = _create_provider_config(client, csrf)

    created = client.post(
        "/api/v1/connections",
        json={"name": "Main connection", "provider_config_id": provider_id},
        headers=_headers(csrf, "connection-create-123456"),
    )
    assert created.status_code == 201, created.text
    connection = created.json()["data"]
    connection_id = connection["id"]
    assert connection["status"] == "pending_authorization"
    assert connection["provider"] == "evolution"
    assert connection["organization_ids"] == []
    assert connection["version"] == 1

    listed = client.get(
        "/api/v1/connections?q=Main&status=pending_authorization&limit=20"
    )
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()["data"]] == [connection_id]

    updated = client.patch(
        f"/api/v1/connections/{connection_id}",
        json={"name": "Renamed", "note": "T03"},
        headers=_headers(csrf, "connection-update-123456", **{"If-Match": '"1"'}),
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["name"] == "Renamed"
    assert updated.json()["data"]["version"] == 2

    stale = client.patch(
        f"/api/v1/connections/{connection_id}",
        json={"note": "stale"},
        headers=_headers(csrf, "connection-update-stale", **{"If-Match": '"1"'}),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    in_use = client.delete(
        f"/api/v1/provider-configs/{provider_id}",
        headers=_headers(csrf, "provider-delete-in-use"),
    )
    assert in_use.status_code == 409
    assert in_use.json()["error"]["code"] == "RESOURCE_IN_USE"

    _, other_csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
            "connections.revoke",
        )
    )
    assert client.get(f"/api/v1/connections/{connection_id}").status_code == 404


def test_connection_create_rejects_provider_config_from_other_scope(
    client, seed_operator
):
    _, csrf = seed_operator(codes=("connections.create", "connections.read"))
    _configure_evolution(client)
    response = client.post(
        "/api/v1/connections",
        json={
            "name": "Missing config",
            "provider_config_id": "00000000-0000-4000-8000-000000000999",
        },
        headers=_headers(csrf, "connection-missing-config"),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_patch_connection_without_if_match_is_428(client, seed_operator):
    """缺 If-Match → 428 PRECONDITION_REQUIRED；带正确版本返回 200。"""

    _, csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
        )
    )
    provider_id = _create_provider_config(client, csrf)
    created = client.post(
        "/api/v1/connections",
        json={"name": "If-Match connection", "provider_config_id": provider_id},
        headers=_headers(csrf, "if-match-connection-create"),
    )
    assert created.status_code == 201, created.text
    connection_id = created.json()["data"]["id"]

    missing = client.patch(
        f"/api/v1/connections/{connection_id}",
        json={"note": "missing if-match"},
        headers=_headers(csrf, "if-match-connection-missing"),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.patch(
        f"/api/v1/connections/{connection_id}",
        json={"note": "with if-match"},
        headers=_headers(
            csrf, "if-match-connection-present", **{"If-Match": '"1"'}
        ),
    )
    assert with_version.status_code == 200, with_version.text


def test_archive_connection_outside_terminated_status_is_409(client, seed_operator):
    """pending_authorization 的连接归档 → 409 STATE_CONFLICT（connections/service.py:916）。"""

    _, csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
            "connections.revoke",
        )
    )
    provider_id = _create_provider_config(client, csrf)
    created = client.post(
        "/api/v1/connections",
        json={"name": "归档前连接", "provider_config_id": provider_id},
        headers=_headers(csrf, "connection-archive-create01"),
    )
    assert created.status_code == 201, created.text
    connection_id = created.json()["data"]["id"]
    assert created.json()["data"]["status"] == "pending_authorization"

    blocked = client.post(
        f"/api/v1/connections/{connection_id}/archive",
        headers=_headers(csrf, "connection-archive-blocked01"),
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "STATE_CONFLICT"
