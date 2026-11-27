"""403 负向覆盖：contact-imports 2 格 —— 有效会话 + 缺权限必拒。

    格                                       handler → 权限门                          来源
    GET /contact-imports/{id}                api.py:173 → _guard api.py:37-47          perm
    GET /contact-imports/{id}/rows           api.py:186 → _guard api.py:37-47          perm

`_guard`（`contact_imports/api.py:37-47`）：`_actor`（无会话 → 401）→
`_require_permission(actor, "contacts.import")`（`identity/api.py:178-179`
raise FORBIDDEN/403），读请求无 CSRF 环节，所以 403 只可能来自权限门。
负向用 `no_permission`（active 会话、零权限码）；正向换 `reader`
（仅 `contacts.import`）拿真实 200，证明 403 不是「谁都 403」。
"""

ORIGIN = {"Origin": "http://testserver"}

VALID_BODY = {
    "rows": [
        {
            "phone": "13900001234",
            "display_name": "客户 A",
            "variables": {"first_name": "A"},
        },
        {"phone": "not-a-phone"},
    ],
    "default_region": "CN",
}


def _headers(actor: dict, key: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"], "Idempotency-Key": key}


def _create_import(client, import_setup) -> str:
    admin = import_setup["switch"]("admin")
    created = client.post(
        "/api/v1/contact-imports/manual",
        json=VALID_BODY,
        headers=_headers(admin, "ci403-create-0001"),
    )
    assert created.status_code == 202, created.text
    return created.json()["data"]["resource"]["id"]


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_import_detail_forbidden_without_contacts_import_permission(
    client,
    import_setup,
):
    import_id = _create_import(client, import_setup)

    import_setup["switch"]("no_permission")
    denied = client.get(f"/api/v1/contact-imports/{import_id}", headers=ORIGIN)
    _assert_forbidden(denied)

    import_setup["switch"]("reader")
    allowed = client.get(f"/api/v1/contact-imports/{import_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_import_rows_forbidden_without_contacts_import_permission(
    client,
    import_setup,
):
    import_id = _create_import(client, import_setup)

    import_setup["switch"]("no_permission")
    denied = client.get(f"/api/v1/contact-imports/{import_id}/rows", headers=ORIGIN)
    _assert_forbidden(denied)

    import_setup["switch"]("reader")
    allowed = client.get(f"/api/v1/contact-imports/{import_id}/rows", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
