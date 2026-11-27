"""422 负向覆盖：privacy-requests 8 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /privacy-requests                          ?limit=101    query limit   api.py:116
    POST /privacy-requests                          body 缺 subject_type        api.py:68
    GET  /privacy-requests/{id}                     id 非 UUID                  api.py:130
    POST /privacy-requests/{id}/reject              id 非 UUID                  api.py:165
    POST /privacy-requests/{id}/approve             id 非 UUID                  api.py:204
    GET  /privacy-requests/{id}/export              id 非 UUID                  api.py:232
    GET  /privacy-requests/{id}/erase               id 非 UUID                  api.py:255
    POST /privacy-requests/{id}/download-tickets    id 非 UUID                  api.py:276

八格的 422 都在进入 handler 之前；路径参数非法时先于 `_actor`/权限/CSRF 判定。
正向对照：列表 200、创建 201、详情 200、approve/reject 带 If-Match 后 200，
export/erase/download-tickets 落门后业务码（请求尚未进入可导出/可擦除状态）。
"""

import uuid

import pyotp

from tests.integration.privacy.conftest import PASSWORD

ORIGIN = {"Origin": "http://testserver"}


def _login(client, actor: dict) -> str:
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": actor["tenant"]["code"],
            "username": actor["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    if response.status_code == 202:
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": response.json()["data"]["challenge_id"],
                "code": pyotp.TOTP(actor["secret"]).now(),
            },
            headers=ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    else:
        assert response.status_code == 200, response.text
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create(client, setup, csrf: str, *, action: str = "erase") -> dict:
    created = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": setup["contact_id"],
            "action": action,
            "reason": "422 覆盖用合成请求",
        },
        headers=_headers(csrf, **{"Idempotency-Key": f"prv422-{uuid.uuid4().hex}"}),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def test_privacy_list_rejects_out_of_range_limit(client, privacy_setup):
    csrf = _login(client, privacy_setup["reviewer"])

    denied = client.get("/api/v1/privacy-requests", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/privacy-requests", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert csrf


def test_privacy_create_rejects_missing_subject_type(client, privacy_setup):
    csrf = _login(client, privacy_setup["requester"])

    denied = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_id": privacy_setup["contact_id"],
            "action": "erase",
            "reason": "缺主体类型",
        },
        headers=_headers(csrf, **{"Idempotency-Key": "prv422-create-denied-0001"}),
    )
    _assert_validation(denied, "subject_type")

    created = _create(client, privacy_setup, csrf)
    assert created["decision"] == "pending"


def test_privacy_detail_rejects_malformed_id(client, privacy_setup):
    csrf = _login(client, privacy_setup["reviewer"])
    request = _create(client, privacy_setup, csrf)

    denied = client.get("/api/v1/privacy-requests/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "request_id")

    allowed = client.get(f"/api/v1/privacy-requests/{request['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_privacy_reject_rejects_malformed_id(client, privacy_setup):
    requester_csrf = _login(client, privacy_setup["requester"])
    request = _create(client, privacy_setup, requester_csrf)
    approver_csrf = _login(client, privacy_setup["approver"])

    denied = client.post(
        "/api/v1/privacy-requests/not-a-uuid/reject",
        json={"reason": "拒绝理由"},
        headers=_headers(approver_csrf, **{"If-Match": f'"{request["version"]}"'}),
    )
    _assert_validation(denied, "request_id")

    allowed = client.post(
        f"/api/v1/privacy-requests/{request['id']}/reject",
        json={"reason": "拒绝理由"},
        headers=_headers(approver_csrf, **{"If-Match": f'"{request["version"]}"'}),
    )
    assert allowed.status_code == 200, allowed.text


def test_privacy_approve_rejects_malformed_id(client, privacy_setup):
    requester_csrf = _login(client, privacy_setup["requester"])
    request = _create(client, privacy_setup, requester_csrf)
    approver_csrf = _login(client, privacy_setup["approver"])

    denied = client.post(
        "/api/v1/privacy-requests/not-a-uuid/approve",
        headers=_headers(approver_csrf, **{"If-Match": f'"{request["version"]}"'}),
    )
    _assert_validation(denied, "request_id")

    allowed = client.post(
        f"/api/v1/privacy-requests/{request['id']}/approve",
        headers=_headers(approver_csrf, **{"If-Match": f'"{request["version"]}"'}),
    )
    assert allowed.status_code == 202, allowed.text
    assert allowed.json()["data"]["request"]["decision"] == "approved"


def test_privacy_export_rejects_malformed_id(client, privacy_setup):
    csrf = _login(client, privacy_setup["requester"])
    request = _create(client, privacy_setup, csrf, action="export")

    denied = client.get("/api/v1/privacy-requests/not-a-uuid/export", headers=ORIGIN)
    _assert_validation(denied, "request_id")

    allowed = client.get(f"/api/v1/privacy-requests/{request['id']}/export", headers=ORIGIN)
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"


def test_privacy_erase_rejects_malformed_id(client, privacy_setup):
    csrf = _login(client, privacy_setup["requester"])
    request = _create(client, privacy_setup, csrf)

    denied = client.get("/api/v1/privacy-requests/not-a-uuid/erase", headers=ORIGIN)
    _assert_validation(denied, "request_id")

    allowed = client.get(f"/api/v1/privacy-requests/{request['id']}/erase", headers=ORIGIN)
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"


def test_privacy_download_ticket_rejects_malformed_id(client, privacy_setup):
    csrf = _login(client, privacy_setup["requester"])
    request = _create(client, privacy_setup, csrf, action="export")

    denied = client.post(
        "/api/v1/privacy-requests/not-a-uuid/download-tickets",
        headers=_headers(csrf),
    )
    _assert_validation(denied, "request_id")

    allowed = client.post(
        f"/api/v1/privacy-requests/{request['id']}/download-tickets",
        headers=_headers(csrf),
    )
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"
