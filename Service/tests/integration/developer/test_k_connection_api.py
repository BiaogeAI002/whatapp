"""T05-A K identity: X-API-Key and resource-scoped connection reads."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.connections import service as connection_service
from app.modules.developer.models import ApiKey, ApiRequest

ORIGIN = {"Origin": "http://testserver"}


def mutation_headers(
    csrf: str,
    idempotency_key: str,
    **extra: str,
) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": csrf,
        "Idempotency-Key": idempotency_key,
        **extra,
    }


@pytest.fixture()
def k_setup(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    connections = make_developer_connections(tenant["id"], count=3)
    body = {
        "name": "Scoped connection reader",
        "scopes": ["connections.read"],
        "resource_scope": {
            "connection_ids": [
                connections[0]["id"],
                connections[1]["id"],
            ]
        },
        "expires_at": (
            datetime.now(UTC) + timedelta(days=7)
        ).isoformat().replace("+00:00", "Z"),
    }
    created = client.post(
        "/api/v1/api-keys",
        json=body,
        headers=mutation_headers(
            actor["csrf"],
            "k-connection-key-create",
        ),
    )
    assert created.status_code == 201, created.text
    issued = created.json()["data"]
    return {
        **actor,
        "connections": connections,
        "key_id": issued["key"]["id"],
        "secret": issued["secret"],
    }


def k_headers(secret: str, **extra: str) -> dict[str, str]:
    return {"X-API-Key": secret, **extra}


def test_unknown_malformed_and_http_methods_never_accept_k(
    client,
    k_setup,
):
    client.cookies.clear()
    for value in ("", "malformed", "wak_unknown_secret"):
        response = client.get(
            "/api/v1/connections",
            headers=k_headers(value) if value else None,
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        "/api/v1/connections",
        json={},
        headers=k_headers(
            k_setup["secret"],
            **{"If-Match": '"1"'},
        ),
    )
    assert response.status_code == 401, (
        "POST",
        "/api/v1/connections",
        response.text,
    )

    response = client.patch(
        f"/api/v1/connections/{k_setup['connections'][0]['id']}",
        json={},
        headers=k_headers(
            k_setup["secret"],
            **{"If-Match": '"1"'},
        ),
    )
    assert response.status_code == 401, (
        "PATCH",
        f"/api/v1/connections/{k_setup['connections'][0]['id']}",
        response.text,
    )

    response = client.get(
        "/api/v1/provider-configs",
        headers=k_headers(
            k_setup["secret"],
            **{"If-Match": '"1"'},
        ),
    )
    assert response.status_code == 401, (
        "GET",
        "/api/v1/provider-configs",
        response.text,
    )

    response = client.post(
        "/api/v1/api-keys",
        json={},
        headers=k_headers(
            k_setup["secret"],
            **{"If-Match": '"1"'},
        ),
    )
    assert response.status_code == 401, (
        "POST",
        "/api/v1/api-keys",
        response.text,
    )


def test_resource_scope_filters_list_and_detail(
    client,
    k_setup,
):
    client.cookies.clear()
    listed = client.get(
        "/api/v1/connections",
        headers=k_headers(k_setup["secret"]),
    )
    assert listed.status_code == 200, listed.text
    assert {row["id"] for row in listed.json()["data"]} == {
        k_setup["connections"][0]["id"],
        k_setup["connections"][1]["id"],
    }

    allowed = client.get(
        f"/api/v1/connections/{k_setup['connections'][0]['id']}",
        headers=k_headers(k_setup["secret"]),
    )
    assert allowed.status_code == 200

    outside = client.get(
        f"/api/v1/connections/{k_setup['connections'][2]['id']}",
        headers=k_headers(k_setup["secret"]),
    )
    assert outside.status_code == 404
    assert outside.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_revoked_expired_and_wrong_scope_keys_share_terminal_behavior(
    client,
    k_setup,
    db_engine,
):
    client.cookies.clear()
    with Session(db_engine) as session:
        row = session.get(ApiKey, (k_setup["tenant"]["id"], k_setup["key_id"]))
        assert row is not None
        row.scopes = []
        session.commit()
    wrong_scope = client.get(
        "/api/v1/connections",
        headers=k_headers(k_setup["secret"]),
    )
    assert wrong_scope.status_code == 403
    assert wrong_scope.json()["error"]["code"] == "FORBIDDEN"

    with Session(db_engine) as session:
        row = session.get(ApiKey, (k_setup["tenant"]["id"], k_setup["key_id"]))
        assert row is not None
        row.scopes = ["connections.read"]
        row.status = "revoked"
        session.commit()
    revoked = client.get(
        "/api/v1/connections",
        headers=k_headers(k_setup["secret"]),
    )
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "AUTH_REQUIRED"

    with Session(db_engine) as session:
        row = session.get(ApiKey, (k_setup["tenant"]["id"], k_setup["key_id"]))
        assert row is not None
        row.status = "active"
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        session.commit()
    expired = client.get(
        "/api/v1/connections",
        headers=k_headers(k_setup["secret"]),
    )
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "AUTH_REQUIRED"
    with Session(db_engine) as session:
        row = session.get(ApiKey, (k_setup["tenant"]["id"], k_setup["key_id"]))
    assert row is not None and row.status == "expired"


def test_ambiguous_m_or_k_request_and_request_record(
    client,
    k_setup,
    db_engine,
):
    ambiguous = client.get(
        "/api/v1/connections",
        headers=k_headers(k_setup["secret"]),
    )
    assert ambiguous.status_code == 401
    assert ambiguous.json()["error"]["code"] == "AUTH_REQUIRED"

    client.cookies.clear()
    response = client.get(
        "/api/v1/connections",
        headers={
            **k_headers(k_setup["secret"]),
            "X-Request-ID": "33333333-3333-4333-8333-333333333333",
        },
    )
    assert response.status_code == 200, response.text
    trace_id = response.json()["trace_id"]
    with Session(db_engine) as session:
        request_row = session.execute(
            select(ApiRequest).where(
                ApiRequest.tenant_id == k_setup["tenant"]["id"]
            )
        ).scalar_one()
    assert request_row.api_key_id == k_setup["key_id"]
    assert request_row.actor_id == k_setup["key_id"]
    assert request_row.route == "/api/v1/connections"
    assert request_row.method == "GET"
    assert request_row.status_code == 200
    assert request_row.trace_id == trace_id
    assert k_setup["secret"] not in str(request_row.__dict__)


@pytest.mark.parametrize(
    "cookie_name",
    ["wa_platform_session", "wa_support_session"],
)
def test_platform_or_support_cookie_cannot_supplement_k_request(
    client,
    k_setup,
    cookie_name,
):
    client.cookies.clear()
    client.cookies.set(cookie_name, "another-audience-session")

    response = client.get(
        "/api/v1/connections",
        headers=k_headers(k_setup["secret"]),
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_valid_k_request_records_unhandled_500(
    client,
    k_setup,
    db_engine,
    monkeypatch,
):
    client.cookies.clear()
    request_id = "44444444-4444-4444-8444-444444444444"

    def _fail(*args, **kwargs):
        raise RuntimeError("forced K read failure")

    monkeypatch.setattr(connection_service, "list_connections", _fail)
    with pytest.raises(RuntimeError, match="forced K read failure"):
        client.get(
            "/api/v1/connections",
            headers={
                **k_headers(k_setup["secret"]),
                "X-Request-ID": request_id,
            },
        )

    with Session(db_engine) as session:
        request_row = session.execute(
            select(ApiRequest).where(
                ApiRequest.tenant_id == k_setup["tenant"]["id"]
            )
        ).scalar_one()
    assert request_row.route == "/api/v1/connections"
    assert request_row.method == "GET"
    assert request_row.status_code == 500
    assert request_row.trace_id == request_id
    assert k_setup["secret"] not in str(request_row.__dict__)


def test_connection_reads_advertise_m_or_k_security():
    schema = create_app(Settings(app_env="test")).openapi()
    for path in (
        "/api/v1/connections",
        "/api/v1/connections/{id}",
    ):
        assert schema["paths"][path]["get"]["security"] == [
            {"M": []},
            {"K": []},
        ]
    assert schema["paths"]["/api/v1/connections"]["post"]["security"] == [{"M": []}]
