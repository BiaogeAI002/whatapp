"""F10-A contact and consent API acceptance."""

from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create(client, actor, phone: str = "13800138000", name: str = "客户 A"):
    return client.post(
        "/api/v1/contacts",
        json={
            "phone": phone,
            "default_region": "CN",
            "display_name": name,
            "source": "manual",
            "tags": ["lead", "vip"],
        },
        headers=_headers(actor["csrf"]),
    )


def test_contact_permissions_masking_and_normalization(client, contact_setup):
    client.cookies.clear()
    assert client.get("/api/v1/contacts").status_code == 401

    denied = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    assert client.get("/api/v1/contacts").status_code == 403
    assert _create(client, denied).status_code == 403

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    created = _create(client, admin)
    assert created.status_code == 201, created.text
    assert created.json()["data"]["phone"] == "+8613800138000"
    assert created.json()["data"]["phone_masked"].endswith("8000")
    assert created.json()["data"]["tags"] == ["lead", "vip"]

    replay = _create(client, admin, name="不会覆盖")
    assert replay.status_code == 200
    assert replay.json()["data"]["id"] == created.json()["data"]["id"]
    assert replay.json()["data"]["display_name"] == "客户 A"

    invalid = _create(client, admin, phone="not-a-phone")
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "INVALID_REQUEST"

    masked = contact_setup["switch"](contact_setup["actors"]["masked"])
    listed = client.get("/api/v1/contacts?tag=vip", headers=ORIGIN)
    detail = client.get(
        f"/api/v1/contacts/{created.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert listed.status_code == 200
    assert listed.json()["data"][0]["phone"].endswith("8000")
    assert "13800138000" not in detail.json()["data"]["phone"]
    assert masked["member_id"]


def test_contact_tenant_isolation_patch_and_cursor(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    created = _create(client, admin)
    for index in range(2):
        _create(client, admin, phone=f"1380013800{index + 1}", name=f"客户 {index}")

    first = client.get("/api/v1/contacts?limit=1", headers=ORIGIN)
    assert first.status_code == 200
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    second = client.get(
        f"/api/v1/contacts?limit=1&cursor={cursor}",
        headers=ORIGIN,
    )
    assert second.status_code == 200

    patched = client.patch(
        f"/api/v1/contacts/{created.json()['data']['id']}",
        json={"display_name": "客户 A2", "tags": ["customer"]},
        headers=_headers(admin["csrf"], version=1),
    )
    assert patched.status_code == 200
    assert patched.json()["data"]["version"] == 2

    other = contact_setup["switch"](contact_setup["actors"]["other"])
    hidden = client.get(
        f"/api/v1/contacts/{created.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert hidden.status_code == 404
    assert other["member_id"]


def test_consent_history_latest_state_and_opt_out(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin).json()["data"]["id"]
    now = datetime.now(UTC).replace(tzinfo=None)

    grant = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "grant",
            "source": "signed_form",
            "evidence_ref": "evidence-1",
            "policy_version": "policy-v1",
            "occurred_at": now.isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert grant.status_code == 201, grant.text

    withdraw = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "withdraw",
            "source": "member_request",
            "evidence_ref": "evidence-2",
            "policy_version": "policy-v1",
            "occurred_at": (now + timedelta(seconds=1)).isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert withdraw.status_code == 201
    detail = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=ORIGIN,
    )
    assert detail.json()["data"]["suppressed"] is True

    history = client.get(
        f"/api/v1/contacts/{contact_id}/consents",
        headers=ORIGIN,
    )
    assert [row["action"] for row in history.json()["data"]] == [
        "withdraw",
        "grant",
    ]

    late_grant = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "grant",
            "source": "delayed_import",
            "evidence_ref": "evidence-older",
            "policy_version": "policy-v1",
            "occurred_at": now.isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert late_grant.status_code == 201
    detail = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=ORIGIN,
    )
    assert detail.json()["data"]["suppressed"] is True

    future = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "grant",
            "source": "bad",
            "evidence_ref": "future",
            "policy_version": "v1",
            "occurred_at": (now + timedelta(minutes=6)).isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert future.status_code == 400

    opt_out = client.post(
        f"/api/v1/contacts/{contact_id}/opt-out",
        json={"channel": "whatsapp", "reason": "requested"},
        headers=_headers(admin["csrf"]),
    )
    assert opt_out.status_code == 204
