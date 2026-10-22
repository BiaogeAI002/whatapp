"""T03 API05 skeleton: M-only security, permission gates and explicit 501."""

import uuid

from app.core.config import Settings
from app.main import create_app

_ORIGIN = {"Origin": "http://testserver"}
_ID = str(uuid.uuid4())
_WRITE_HEADERS = {
    **_ORIGIN,
    "X-CSRF-Token": "csrf",
    "Idempotency-Key": "t03-skeleton-idempotency",
    "If-Match": '"1"',
}


def _operations() -> list[tuple[str, str, dict | None, dict[str, str]]]:
    return [
        ("GET", "/api/v1/provider-configs", None, _ORIGIN),
        (
            "POST",
            "/api/v1/provider-configs",
            {"name": "Evolution", "provider": "evolution"},
            _WRITE_HEADERS,
        ),
        ("DELETE", f"/api/v1/provider-configs/{_ID}", None, _WRITE_HEADERS),
        ("GET", "/api/v1/connections", None, _ORIGIN),
        (
            "POST",
            "/api/v1/connections",
            {"name": "Main", "provider_config_id": _ID},
            _WRITE_HEADERS,
        ),
        ("GET", f"/api/v1/connections/{_ID}", None, _ORIGIN),
        ("PATCH", f"/api/v1/connections/{_ID}", {"name": "Renamed"}, _WRITE_HEADERS),
        ("POST", f"/api/v1/connections/{_ID}/onboarding", None, _WRITE_HEADERS),
        (
            "POST",
            f"/api/v1/connections/{_ID}/assignments",
            {"organization_id": _ID, "actions": ["connections.read"]},
            _WRITE_HEADERS,
        ),
        ("POST", f"/api/v1/connections/{_ID}/check", None, _WRITE_HEADERS),
        ("POST", f"/api/v1/connections/{_ID}/revoke", None, _WRITE_HEADERS),
        ("POST", f"/api/v1/connections/{_ID}/archive", None, _WRITE_HEADERS),
        ("GET", f"/api/v1/connections/{_ID}/capabilities", None, _ORIGIN),
        ("GET", f"/api/v1/connections/{_ID}/events", None, _ORIGIN),
    ]


def _call(client, method: str, path: str, body: dict | None, headers: dict[str, str]):
    return client.request(method, path, json=body, headers=headers)


def test_api05_requires_m_session(client):
    for method, path, body, headers in _operations():
        response = _call(client, method, path, body, headers)
        assert response.status_code == 401, (method, path, response.text)
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_api05_requires_route_permission(client, seed_operator):
    _, csrf = seed_operator(codes=("tenant.read",))
    for method, path, body, headers in _operations():
        request_headers = {**headers}
        if "X-CSRF-Token" in request_headers:
            request_headers["X-CSRF-Token"] = csrf
        response = _call(client, method, path, body, request_headers)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] == "FORBIDDEN"


def test_api05_routes_are_registered_and_return_501_after_guard(client, seed_operator):
    _, csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
            "connections.revoke",
        )
    )
    for method, path, body, headers in _operations():
        request_headers = {**headers}
        if "X-CSRF-Token" in request_headers:
            request_headers["X-CSRF-Token"] = csrf
        response = _call(client, method, path, body, request_headers)
        assert response.status_code == 501, (method, path, response.text)
        assert response.json()["error"]["code"] == "FEATURE_NOT_READY"

    webhook = client.post(
        f"/api/v1/webhooks/provider/{_ID}",
        json={"event": "connection.update", "apikey": "never-echo"},
        headers={"X-WA-Webhook-Token": "local-token"},
    )
    assert webhook.status_code == 501
    assert webhook.json()["error"]["code"] == "FEATURE_NOT_READY"


def test_api05_openapi_is_m_only_for_t03():
    schema = create_app(Settings(app_env="test")).openapi()
    expected = {
        "/api/v1/provider-configs": {"get", "post"},
        "/api/v1/provider-configs/{id}": {"delete"},
        "/api/v1/connections": {"get", "post"},
        "/api/v1/connections/{id}": {"get", "patch"},
        "/api/v1/connections/{id}/onboarding": {"post"},
        "/api/v1/connections/{id}/assignments": {"post"},
        "/api/v1/connections/{id}/check": {"post"},
        "/api/v1/connections/{id}/revoke": {"post"},
        "/api/v1/connections/{id}/archive": {"post"},
        "/api/v1/connections/{id}/capabilities": {"get"},
        "/api/v1/connections/{id}/events": {"get"},
        "/api/v1/webhooks/provider/{connection_id}": {"post"},
    }
    for path, methods in expected.items():
        assert path in schema["paths"]
        assert methods <= set(schema["paths"][path])
        for method in methods:
            security = schema["paths"][path][method].get("security", [])
            if path.startswith("/api/v1/webhooks/"):
                assert security == []
            else:
                assert security == [{"M": []}], (path, method, security)
