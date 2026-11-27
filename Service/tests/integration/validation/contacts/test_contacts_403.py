"""403 = 有效会话 + 缺该 op 的权限（不是未登录）。

判据：`code == "FORBIDDEN"`，且**同一 op 带齐权限时不是 403**（反证）。
每格两条断言必须成对出现：只有 403 没有反证的，等于没证明权限判定真的生效。
夹具来自 `tests/integration/contacts/conftest.py`（admin 全权、no_permission 零码）。
"""

from datetime import UTC, datetime

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN", response.text


def _create(client, admin) -> str:
    created = client.post(
        "/api/v1/contacts",
        json={
            "phone": "13800138000",
            "default_region": "CN",
            "display_name": "403 客户",
            "source": "manual",
            "tags": ["lead"],
        },
        headers=_headers(admin["csrf"]),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]["id"]


def test_get_detail_requires_permission(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin)

    actor = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    denied = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=_headers(actor["csrf"]),
    )
    _assert_forbidden(denied)

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    allowed = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=_headers(admin["csrf"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_patch_detail_requires_permission(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin)

    actor = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    denied = client.patch(
        f"/api/v1/contacts/{contact_id}",
        json={"display_name": "越权改名"},
        headers=_headers(actor["csrf"], version=1),
    )
    _assert_forbidden(denied)

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    allowed = client.patch(
        f"/api/v1/contacts/{contact_id}",
        json={"display_name": "合法改名"},
        headers=_headers(admin["csrf"], version=1),
    )
    assert allowed.status_code == 200, allowed.text


def test_get_consents_requires_permission(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin)

    actor = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    denied = client.get(
        f"/api/v1/contacts/{contact_id}/consents",
        headers=_headers(actor["csrf"]),
    )
    _assert_forbidden(denied)

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    allowed = client.get(
        f"/api/v1/contacts/{contact_id}/consents",
        headers=_headers(admin["csrf"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_post_consents_requires_permission(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin)
    body = {
        "channel": "whatsapp",
        "purpose": "marketing",
        "action": "grant",
        "source": "signed_form",
        "evidence_ref": "evidence-403",
        "policy_version": "policy-v1",
        "occurred_at": datetime.now(UTC).replace(tzinfo=None).isoformat(),
    }

    actor = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    denied = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json=body,
        headers=_headers(actor["csrf"]),
    )
    _assert_forbidden(denied)

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    allowed = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json=body,
        headers=_headers(admin["csrf"]),
    )
    assert allowed.status_code == 201, allowed.text


def test_opt_out_requires_permission(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin)

    actor = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    denied = client.post(
        f"/api/v1/contacts/{contact_id}/opt-out",
        json={"channel": "whatsapp", "reason": "越权退订"},
        headers=_headers(actor["csrf"]),
    )
    _assert_forbidden(denied)

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    allowed = client.post(
        f"/api/v1/contacts/{contact_id}/opt-out",
        json={"channel": "whatsapp", "reason": "合法退订"},
        headers=_headers(admin["csrf"]),
    )
    assert allowed.status_code == 204, allowed.text
