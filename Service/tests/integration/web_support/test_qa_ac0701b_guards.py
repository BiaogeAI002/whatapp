"""AC07.01 本轮新增两处针对性复验（公开面 404/封套细节）。"""

import uuid

import pytest


ORIGIN = {"Origin": "http://testserver"}
SITE = "qa-ac0701-guard-site"


@pytest.fixture(autouse=True)
def _clean(clean_tables):
    return clean_tables


@pytest.fixture()
def site_env(make_tenant, monkeypatch):
    tenant = make_tenant()
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "true")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_TENANT_ID", tenant["id"])
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_SITE_SLUG", SITE)
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_IP", "100")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_SITE", "500")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_MESSAGE_PER_MINUTE", "200")
    return tenant


def _bearer(token):
    return {**ORIGIN, "Authorization": f"Bearer {token}"}


def test_non_uuid_conversation_id_is_404_not_500(client, site_env):
    issued = client.post(
        "/public/visitor-sessions",
        json={"site_slug": SITE, "tab_id": str(uuid.uuid4()), "privacy_version": "v1"},
        headers=ORIGIN,
    )
    assert issued.status_code == 201, issued.text
    token = issued.json()["data"]["token"]
    response = client.get(
        "/public/conversations/not-a-uuid/messages",
        headers=_bearer(token),
    )
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    print(
        f"PROBE guard_non_uuid status={response.status_code} "
        f"code={response.json()['error']['code']}",
        flush=True,
    )


def test_disabled_404_keeps_no_store_cache_control(client, site_env, monkeypatch):
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "false")
    conversation_id = str(uuid.uuid4())
    response = client.get(
        f"/public/conversations/{conversation_id}/messages",
        headers=_bearer("dummy-token"),
    )
    assert response.status_code == 404, response.text
    assert response.headers.get("Cache-Control") == "private, no-store", dict(
        response.headers
    )
    print(
        f"PROBE guard_disabled_cache status={response.status_code} "
        f"cache_control={response.headers.get('Cache-Control')}",
        flush=True,
    )
