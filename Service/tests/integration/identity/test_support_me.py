"""S Cookie 恢复当前会话；响应白名单与签发 DTO 一致，不依赖浏览器缓存。"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from support_fixtures import p_login

from app.modules.identity import security

URL = "/api/v1/support-auth/me"
KEYS = {
    "support_session_id", "grant_id", "tenant_code",
    "allowed_actions", "resource_scope", "expires_at",
}


def test_cookie_restores_current_s_view_and_logout_without_local_metadata(
    client, db_engine, make_tenant, make_user, make_platform_membership,
    make_support_grant, mfa_keyring,
):
    csrf, _, member_id, _ = p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    p_token = client.cookies.get("wa_platform_session")
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"], support_user_id=member_id,
        allowed_actions=["members.read"], resource_scope='{"member_ids": []}',
        expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
    )
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers={"Origin": "http://testserver", "X-CSRF-Token": csrf},
    )
    assert created.status_code == 201, created.text
    token = client.cookies.get("wa_support_session")
    client.cookies.clear()
    client.cookies.set("wa_support_session", token)
    restored = client.get(URL)
    assert restored.status_code == 200, restored.text
    assert restored.headers["cache-control"] == "no-store"
    assert set(restored.json()) == {"data", "trace_id"}
    view = restored.json()["data"]
    assert set(view) == KEYS
    assert view == created.json()["data"]
    assert "tenant_id" not in view and "platform_session_id" not in view
    assert token not in restored.text
    s_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    left = client.delete(
        f"/api/v1/support-sessions/{view['support_session_id']}",
        headers={"Origin": "http://testserver", "X-CSRF-Token": s_csrf},
    )
    assert left.status_code == 204, left.text
    client.cookies.clear()
    client.cookies.set("wa_support_session", token)
    assert client.get(URL).status_code == 401
    client.cookies.clear()
    client.cookies.set("wa_platform_session", p_token)
    assert client.get("/api/v1/platform-auth/me").status_code == 200
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("invalidated", ["grant", "platform", "expired"])
def test_s_me_rechecks_bound_authorization(
    client, db_engine, make_tenant, make_user, make_platform_membership,
    make_support_grant, mfa_keyring, invalidated,
):
    csrf, _, member_id, _ = p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    p_token = client.cookies.get("wa_platform_session")
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"], support_user_id=member_id,
        allowed_actions=["members.read"], resource_scope='{}',
        expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
    )
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers={"Origin": "http://testserver", "X-CSRF-Token": csrf},
    )
    assert created.status_code == 201, created.text
    with db_engine.begin() as connection:
        if invalidated == "platform":
            connection.execute(
                text("UPDATE platform_sessions SET status='revoked' WHERE token_hash=:h"),
                {"h": security.token_hash(p_token)},
            )
        else:
            assignment = (
                "revoked_at=UTC_TIMESTAMP(6)" if invalidated == "grant"
                else "expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND"
            )
            connection.execute(
                text(
                    f"UPDATE support_access_grants SET {assignment}"
                    " WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": grant["id"]},
            )
    response = client.get(URL)
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.parametrize(
    "cookie", [None, "wa_session", "wa_platform_session", "wa_support_session"]
)
def test_s_me_rejects_other_audiences_and_invalid_tokens(client, cookie):
    client.cookies.clear()
    if cookie:
        client.cookies.set(cookie, "invalid-test-token")
    response = client.get(URL)
    assert response.status_code == 401, response.text
