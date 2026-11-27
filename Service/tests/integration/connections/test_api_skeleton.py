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




def test_api05_requires_m_session(client):
    response = client.get(
        "/api/v1/provider-configs",
        headers=_ORIGIN,
    )
    assert response.status_code == 401, (
        "GET",
        "/api/v1/provider-configs",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        "/api/v1/provider-configs",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.delete(
        f"/api/v1/provider-configs/{_ID}",
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "DELETE",
        f"/api/v1/provider-configs/{_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        "/api/v1/connections",
        headers=_ORIGIN,
    )
    assert response.status_code == 401, (
        "GET",
        "/api/v1/connections",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        "/api/v1/connections",
        json={"name": "Main", "provider_config_id": _ID},
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        "/api/v1/connections",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        f"/api/v1/connections/{_ID}",
        headers=_ORIGIN,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/connections/{_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.patch(
        f"/api/v1/connections/{_ID}",
        json={"name": "Renamed"},
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "PATCH",
        f"/api/v1/connections/{_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/connections/{_ID}/onboarding",
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/connections/{_ID}/onboarding",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/connections/{_ID}/assignments",
        json={"organization_id": _ID, "actions": ["connections.read"]},
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/connections/{_ID}/assignments",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/connections/{_ID}/check",
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/connections/{_ID}/check",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/connections/{_ID}/revoke",
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/connections/{_ID}/revoke",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/connections/{_ID}/archive",
        headers=_WRITE_HEADERS,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/connections/{_ID}/archive",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        f"/api/v1/connections/{_ID}/capabilities",
        headers=_ORIGIN,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/connections/{_ID}/capabilities",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        f"/api/v1/connections/{_ID}/events",
        headers=_ORIGIN,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/connections/{_ID}/events",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"



def test_api05_requires_route_permission(client, seed_operator):
    _, csrf = seed_operator(codes=("tenant.read",))
    response = client.get(
        "/api/v1/provider-configs",
        headers=_ORIGIN,
    )
    assert response.status_code == 403, (
        "GET",
        "/api/v1/provider-configs",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        "/api/v1/provider-configs",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.delete(
        f"/api/v1/provider-configs/{_ID}",
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "DELETE",
        f"/api/v1/provider-configs/{_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        "/api/v1/connections",
        headers=_ORIGIN,
    )
    assert response.status_code == 403, (
        "GET",
        "/api/v1/connections",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        "/api/v1/connections",
        json={"name": "Main", "provider_config_id": _ID},
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        "/api/v1/connections",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        f"/api/v1/connections/{_ID}",
        headers=_ORIGIN,
    )
    assert response.status_code == 403, (
        "GET",
        f"/api/v1/connections/{_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.patch(
        f"/api/v1/connections/{_ID}",
        json={"name": "Renamed"},
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "PATCH",
        f"/api/v1/connections/{_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/connections/{_ID}/onboarding",
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/connections/{_ID}/onboarding",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/connections/{_ID}/assignments",
        json={"organization_id": _ID, "actions": ["connections.read"]},
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/connections/{_ID}/assignments",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/connections/{_ID}/check",
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/connections/{_ID}/check",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/connections/{_ID}/revoke",
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/connections/{_ID}/revoke",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/connections/{_ID}/archive",
        headers={**_WRITE_HEADERS, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/connections/{_ID}/archive",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        f"/api/v1/connections/{_ID}/capabilities",
        headers=_ORIGIN,
    )
    assert response.status_code == 403, (
        "GET",
        f"/api/v1/connections/{_ID}/capabilities",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        f"/api/v1/connections/{_ID}/events",
        headers=_ORIGIN,
    )
    assert response.status_code == 403, (
        "GET",
        f"/api/v1/connections/{_ID}/events",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"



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
            elif method == "get" and path in {
                "/api/v1/connections",
                "/api/v1/connections/{id}",
            }:
                assert security == [{"M": []}, {"K": []}]
            else:
                assert security == [{"M": []}], (path, method, security)
