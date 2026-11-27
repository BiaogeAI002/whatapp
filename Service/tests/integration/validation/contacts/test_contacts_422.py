"""422 负向覆盖：contacts 7 格 —— 请求参数校验失败（VALIDATION_FAILED）。

七格的 422 都发生在**进入 handler 之前**的请求校验阶段（FastAPI 在 solve 阶段
抛 RequestValidationError，统一由 `app/core/errors.py:122-136` 封成 422 +
`VALIDATION_FAILED` + `details[{field, reason}]`）：

    GET   /contacts                  ?limit=101     query limit ge=1,le=100   api.py:64
    POST  /contacts                  body 缺 phone  CreateContactRequest      api.py:96
    GET   /contacts/{id}             id 非 UUID     path id: UUID            api.py:123
    PATCH /contacts/{id}             id 非 UUID     path id: UUID            api.py:149
    GET   /contacts/{id}/consents    id 非 UUID     path id: UUID            api.py:175
    POST  /contacts/{id}/consents    id 非 UUID     path id: UUID            api.py:196
    POST  /contacts/{id}/opt-out     id 非 UUID     path id: UUID            api.py:223

每格都带一条**正向对照**：同一 op 换合法输入拿到 200/201/204，证明 422 是
「这一项输入非法」而不是「这个端点对所有请求都 422」。负向都带有效会话
（admin），因此 422 不是被 401/403 抢先后的落空。
"""

from datetime import UTC, datetime

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"], **extra}


def _create(client, actor: dict, *, phone: str = "13800138000") -> dict:
    created = client.post(
        "/api/v1/contacts",
        json={
            "phone": phone,
            "default_region": "CN",
            "display_name": "422 客户",
            "source": "manual",
        },
        headers=_headers(actor),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_list_contacts_rejects_out_of_range_limit(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])

    denied = client.get("/api/v1/contacts", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/contacts", params={"limit": 100}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert admin["csrf"]


def test_create_contact_rejects_missing_phone(client, contact_setup):
    contact_setup["switch"](contact_setup["actors"]["admin"])

    denied = client.post(
        "/api/v1/contacts",
        json={"display_name": "缺手机号", "source": "manual"},
        headers=_headers(contact_setup["switch"](contact_setup["actors"]["admin"])),
    )
    _assert_validation(denied, "phone")

    allowed = client.post(
        "/api/v1/contacts",
        json={
            "phone": "13800138001",
            "default_region": "CN",
            "display_name": "合法客户",
            "source": "manual",
        },
        headers=_headers(contact_setup["switch"](contact_setup["actors"]["admin"])),
    )
    assert allowed.status_code == 201, allowed.text


def test_contact_detail_rejects_malformed_id(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact = _create(client, admin)

    denied = client.get("/api/v1/contacts/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/contacts/{contact['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_patch_contact_rejects_malformed_id(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact = _create(client, admin)

    denied = client.patch(
        "/api/v1/contacts/not-a-uuid",
        json={"display_name": "改名"},
        headers=_headers(admin),
    )
    _assert_validation(denied, "id")

    allowed = client.patch(
        f"/api/v1/contacts/{contact['id']}",
        json={"display_name": "改名"},
        headers=_headers(admin, **{"If-Match": f'"{contact["version"]}"'}),
    )
    assert allowed.status_code == 200, allowed.text


def test_contact_consents_rejects_malformed_id(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact = _create(client, admin)

    denied = client.get("/api/v1/contacts/not-a-uuid/consents", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/contacts/{contact['id']}/consents", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_contact_consent_create_rejects_malformed_id(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact = _create(client, admin)
    body = {
        "channel": "whatsapp",
        "purpose": "service",
        "action": "grant",
        "source": "客户口头同意",
        "evidence_ref": "ticket-422",
        "policy_version": "v1",
        "occurred_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }

    denied = client.post(
        "/api/v1/contacts/not-a-uuid/consents",
        json=body,
        headers=_headers(admin),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/contacts/{contact['id']}/consents",
        json=body,
        headers=_headers(admin),
    )
    assert allowed.status_code == 201, allowed.text


def test_contact_opt_out_rejects_malformed_id(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact = _create(client, admin)
    body = {"channel": "whatsapp", "reason": "客户要求停止"}

    denied = client.post(
        "/api/v1/contacts/not-a-uuid/opt-out",
        json=body,
        headers=_headers(admin),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/contacts/{contact['id']}/opt-out",
        json=body,
        headers=_headers(admin),
    )
    assert allowed.status_code == 204, allowed.text
