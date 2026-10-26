"""T05-A M 面 API key 生命周期。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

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
    "messages.read",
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


def test_api_key_routes_require_explicit_permission(
    client,
    developer_operator,
):
    developer_operator(codes=("connections.read", "members.update"))

    listed = client.get("/api/v1/api-keys")
    assert listed.status_code == 403
    assert listed.json()["error"]["code"] == "FORBIDDEN"


def test_api_key_mutations_require_csrf(
    client,
    key_setup,
):
    body = _create_body(key_setup["connections"][:1])
    response = client.post(
        "/api/v1/api-keys",
        json=body,
        headers={
            "Origin": "http://testserver",
            "Idempotency-Key": "api-key-missing-csrf",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_create_rechecks_supported_scope_against_actor_permission(
    client,
    developer_operator,
    make_developer_connections,
):
    actor = developer_operator(
        codes=("api_keys.create", "members.update"),
    )
    connections = make_developer_connections(actor["tenant"]["id"], count=1)

    response = client.post(
        "/api/v1/api-keys",
        json=_create_body(connections),
        headers=headers(actor["csrf"], "api-key-actor-scope"),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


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


def test_concurrent_create_with_same_idempotency_key_returns_one_key(
    client,
    key_setup,
    db_engine,
):
    body = _create_body(key_setup["connections"][:1])
    request_headers = headers(key_setup["csrf"], "api-key-create-concurrent")
    barrier = Barrier(2)

    def _create() -> tuple[int, dict]:
        barrier.wait()
        response = client.post(
            "/api/v1/api-keys",
            json=body,
            headers=request_headers,
        )
        assert response.status_code == 201, response.text
        return response.status_code, response.json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        issued = list(pool.map(lambda _: _create(), range(2)))

    assert issued[0][1]["key"]["id"] == issued[1][1]["key"]["id"]
    assert sorted(item[1]["secret_available"] for item in issued) == [False, True]
    with Session(db_engine) as session:
        assert session.execute(select(ApiKey)).scalars().one().id == issued[0][1]["key"]["id"]
        assert len(list(session.execute(select(IdempotencyRecord)).scalars())) == 1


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


def test_create_messages_read_scope(
    client,
    key_setup,
):
    body = _create_body(key_setup["connections"][:1])
    body["scopes"] = ["messages.read"]
    response = client.post(
        "/api/v1/api-keys",
        json=body,
        headers=headers(key_setup["csrf"], "api-key-messages-scope"),
    )

    assert response.status_code == 201, response.text
    assert response.json()["data"]["key"]["scopes"] == ["messages.read"]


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
    assert rotated_data["key"]["scopes"] == issued["key"]["scopes"]
    with Session(db_engine) as session:
        rotated_row = session.get(ApiKey, (key_setup["tenant"]["id"], key_id))
        assert rotated_row is not None
        assert rotated_row.resource_scope == {
            "connection_ids": [key_setup["connections"][0]["id"]]
        }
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
    assert replay.headers["cache-control"] == "no-store"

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


def test_concurrent_rotate_with_same_idempotency_key_returns_one_rotation(
    client,
    key_setup,
    db_engine,
):
    issued = client.post(
        "/api/v1/api-keys",
        json=_create_body(key_setup["connections"][:1]),
        headers=headers(key_setup["csrf"], "api-key-rotate-concurrent-create"),
    ).json()["data"]
    key_id = issued["key"]["id"]
    request_headers = headers(
        key_setup["csrf"],
        "api-key-rotate-concurrent",
        **{"If-Match": '"1"'},
    )
    barrier = Barrier(2)

    def _rotate() -> tuple[int, dict]:
        barrier.wait()
        response = client.post(
            f"/api/v1/api-keys/{key_id}/rotate",
            headers=request_headers,
        )
        assert response.status_code == 200, response.text
        return response.status_code, response.json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        rotated = list(pool.map(lambda _: _rotate(), range(2)))

    assert rotated[0][1]["key"]["id"] == key_id
    assert rotated[1][1]["key"]["id"] == key_id
    assert rotated[0][1]["key"]["version"] == rotated[1][1]["key"]["version"] == 2
    assert sorted(item[1]["secret_available"] for item in rotated) == [False, True]
    with Session(db_engine) as session:
        row = session.get(ApiKey, (key_setup["tenant"]["id"], key_id))
        assert row is not None and row.version == 2
        records = list(
            session.execute(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.operation == "api_key.rotate"
                )
            ).scalars()
        )
    assert len(records) == 1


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
