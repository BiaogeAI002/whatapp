"""API11 read contracts: distinguish missing session from missing permission."""

import pytest

from app.modules.identity.security import hash_password


@pytest.mark.parametrize("collection", ["campaigns", "content-presets", "message-templates"])
def test_anonymous_collection_read_requires_member_session(client, collection):
    response = client.get(f"/api/v1/{collection}", params={"limit": 1})
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "AUTH_REQUIRED"
    assert body["trace_id"] == response.headers["X-Request-ID"]
    assert body.get("data") is None


@pytest.mark.parametrize(
    ("collection", "permission"),
    [("campaigns", "campaigns.read"), ("message-templates", "message_templates.read")],
)
def test_member_collection_read_requires_permission(
    client,
    make_tenant,
    make_user,
    make_membership,
    collection,
    permission,
):
    tenant = make_tenant()
    password = "synthetic-contract-password"
    user = make_user(password_hash=hash_password(password))
    member = make_membership(tenant_id=tenant["id"], user_id=user["id"], status="active")
    login = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://testserver"},
        json={
            "tenant_code": tenant["code"],
            "username": member["login_name"],
            "password": password,
        },
    )
    assert login.status_code == 200
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    actor = me.json()["data"]
    assert actor["member"]["id"] == member["id"]
    assert permission not in actor["permissions"]

    response = client.get(f"/api/v1/{collection}", params={"limit": 1})
    assert response.status_code == 403
    body = response.json()
    assert body["error"]["code"] == "FORBIDDEN"
    assert body["trace_id"] == response.headers["X-Request-ID"]
    assert body.get("data") is None
