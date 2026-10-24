"""T05-A M 面 API key 生命周期。"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.developer.models import ApiKey, IdempotencyRecord
from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
API_KEY_PERMISSIONS = (
    "api_keys.read",
    "api_keys.create",
    "api_keys.rotate",
    "api_keys.revoke",
    "connections.read",
)


def headers(csrf: str, idempotency_key: str | None = None, **extra: str) -> dict[str, str]:
    value = {**ORIGIN, "X-CSRF-Token": csrf, **extra}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    return value


@pytest.fixture()
def key_setup(developer_operator, make_tenant, make_developer_connections):
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    connections = make_developer_connections(tenant["id"])
    return {
        **actor,
        "connections": connections,
    }


def _create_body(connections: list[dict], *, name: str = "Developer key") -> dict:
    return {
        "name": name,
        "scopes": ["connections.read"],
        "resource_scope": {
            "connection_ids": [row["id"] for row in connections],
        },
        "expires_at": (
            datetime.now(UTC) + timedelta(days=30)
        ).isoformat().replace("+00:00", "Z"),
    }


def test_api_key_management_permissions_are_admin_sensitive():
    assert {
        "api_keys.read",
        "api_keys.create",
        "api_keys.rotate",
        "api_keys.revoke",
    } <= sec.ADMIN_PERMISSIONS


def test_api_key_routes_require_m_session(client):
    response = client.get("/api/v1/api-keys")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_create_replay_and_list_never_reveal_secret(
    client,
    key_setup,
    db_engine,
):
    body = _create_body(key_setup["connections"])
    create_headers = headers(
        key_setup["csrf"],
        "api-key-create-123456",
    )
    first = client.post("/api/v1/api-keys", json=body, headers=create_headers)
    assert first.status_code == 201, first.text
    assert first.headers["cache-control"] == "no-store"
    issued = first.json()["data"]
    assert issued["key"]["name"] == "Developer key"
    assert issued["key"]["status"] == "active"
    assert issued["secret"].startswith(f"wak_{issued['key']['prefix']}_")
    assert issued["secret_available"] is True

    replay = client.post("/api/v1/api-keys", json=body, headers=create_headers)
    assert replay.status_code == 201, replay.text
    replayed = replay.json()["data"]
    assert replayed["key"]["id"] == issued["key"]["id"]
    assert replayed["secret"] is None
    assert replayed["secret_available"] is False

    conflict = client.post(
        "/api/v1/api-keys",
        json={**body, "name": "Different request"},
        headers=create_headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "STATE_CONFLICT"

    listed = client.get("/api/v1/api-keys")
    assert listed.status_code == 200, listed.text
    serialized = listed.text
    assert issued["secret"] not in serialized
    assert "secret_hash" not in serialized
    assert listed.json()["data"][0]["id"] == issued["key"]["id"]

    with Session(db_engine) as session:
        row = session.get(
            ApiKey,
            (key_setup["tenant"]["id"], issued["key"]["id"]),
        )
        idempotency_count = len(
            list(session.execute(select(IdempotencyRecord)).scalars())
        )
    assert row is not None
    assert row.secret_hash != issued["secret"]
    assert issued["secret"] not in row.secret_hash
    assert idempotency_count == 1


def test_create_rejects_cross_tenant_connection_and_scope_escalation(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    other_connections = make_developer_connections(make_tenant()["id"], count=1)

    cross_tenant = client.post(
        "/api/v1/api-keys",
        json=_create_body(other_connections),
        headers=headers(actor["csrf"], "api-key-cross-tenant"),
    )
    assert cross_tenant.status_code == 404
    assert cross_tenant.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    own_connections = make_developer_connections(tenant["id"], count=1)
    body = _create_body(own_connections)
    body["scopes"] = ["messages.send"]
    escalated = client.post(
        "/api/v1/api-keys",
        json=body,
        headers=headers(actor["csrf"], "api-key-scope-escalation"),
    )
    assert escalated.status_code == 403
    assert escalated.json()["error"]["code"] == "FORBIDDEN"


def test_rotate_requires_cas_and_revoke_is_terminal(
    client,
    key_setup,
    db_engine,
):
    issued = client.post(
        "/api/v1/api-keys",
        json=_create_body(key_setup["connections"][:1]),
        headers=headers(key_setup["csrf"], "api-key-rotate-create"),
    ).json()["data"]
    key_id = issued["key"]["id"]
    old_prefix = issued["key"]["prefix"]

    missing_if_match = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=headers(key_setup["csrf"], "api-key-rotate-missing"),
    )
    assert missing_if_match.status_code == 428

    rotated = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=headers(
            key_setup["csrf"],
            "api-key-rotate-success",
            **{"If-Match": '"1"'},
        ),
    )
    assert rotated.status_code == 200, rotated.text
    rotated_data = rotated.json()["data"]
    assert rotated_data["key"]["id"] == key_id
    assert rotated_data["key"]["version"] == 2
    assert rotated_data["key"]["prefix"] != old_prefix
    assert rotated_data["secret_available"] is True

    replay = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=headers(
            key_setup["csrf"],
            "api-key-rotate-success",
            **{"If-Match": '"1"'},
        ),
    )
    assert replay.status_code == 200
    assert replay.json()["data"]["secret"] is None

    revoked = client.delete(
        f"/api/v1/api-keys/{key_id}",
        headers=headers(key_setup["csrf"]),
    )
    assert revoked.status_code == 204
    revoked_again = client.delete(
        f"/api/v1/api-keys/{key_id}",
        headers=headers(key_setup["csrf"]),
    )
    assert revoked_again.status_code == 204
    listed = client.get("/api/v1/api-keys").json()["data"]
    assert listed[0]["status"] == "revoked"
    assert listed[0]["version"] == 3

    with Session(db_engine) as session:
        row = session.get(ApiKey, (key_setup["tenant"]["id"], key_id))
    assert row is not None and row.status == "revoked"


def test_expired_key_status_is_materialized_on_read(
    client,
    key_setup,
    db_engine,
):
    issued = client.post(
        "/api/v1/api-keys",
        json=_create_body(key_setup["connections"][:1], name="Expiring key"),
        headers=headers(key_setup["csrf"], "api-key-expire-create"),
    ).json()["data"]
    key_id = issued["key"]["id"]
    with Session(db_engine) as session:
        row = session.get(ApiKey, (key_setup["tenant"]["id"], key_id))
        assert row is not None
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            seconds=1
        )
        session.commit()
    listed = client.get("/api/v1/api-keys")
    assert listed.json()["data"][0]["status"] == "expired"
