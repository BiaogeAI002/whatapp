"""F21 隐私请求 —— 404 两格：未知 id 的 approve 与 reject。

出口层级（L2 资源取行）：
  * `service.reject_request` 按 `(tenant_id, id)` 取行，`None` → 404「隐私请求不存在」
    （`app/modules/privacy/service.py:35`，取行在 `:337` 一带）；
  * `service.approve_request` 同样先取行，`None` → 404 同一文案（同文件 `:377` 一带）。
  两处都在版本门 409、审批状态门 409、自审门 403 之前——所以不存在 id 必然先落 404。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话。
  2. `_require_permission(actor_view, "privacy.approve")` → 403；actor 持该码，走不到。
     注意 `privacy.approve` 属 `ADMIN_PERMISSIONS`（`identity/security.py:104`），
     所以登录走 `202 challenge → verify(TOTP) → /auth/csrf`（§7.5）。
  3. `check_csrf(request, session_id)` → 403；带 Origin + 该会话 X-CSRF-Token。
  4. `_if_match_version(request)` → 缺头 428、非法 400；带合法 `If-Match: "1"`。
  5. 422 参数门：`request_id` 用合法 UUID；reject 带合法 `RejectPrivacyRequest`（reason 1..500）。
  取行之后的版本/状态门对不存在的行无从触发，这正是这两格的构造前提。

正向对照：用 requester 真实发起一条待审 export 请求，再用同一 approver 对它
reject（200，decision=rejected）与 approve（202，decision=approved），
证明 404 来自取行而不是别的门。
"""

import uuid

import pyotp

from tests.integration.privacy.conftest import PASSWORD

ORIGIN = {"Origin": "http://testserver"}
_NOT_FOUND = "隐私请求不存在"


def _login(client, actor) -> str:
    """登录并返回该会话的 CSRF token；零权限成员走 200，有管理码走 202 + MFA。"""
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


def _pending_export_request(client, setup) -> dict:
    """用 requester 发起一条同租户真实待审 export 请求（申请人 ≠ 审批人）。"""
    csrf = _login(client, setup["requester"])
    created = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": setup["contact_id"],
            "action": "export",
            "reason": "synthetic 404 positive control",
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"privacy-404-{uuid.uuid4()}",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _write_headers(csrf: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, "If-Match": '"1"'}


def test_reject_unknown_privacy_request_returns_not_found(client, privacy_setup):
    csrf = _login(client, privacy_setup["approver"])

    response = client.post(
        f"/api/v1/privacy-requests/{uuid.uuid4()}/reject",
        json={"reason": "不存在的隐私请求"},
        headers=_write_headers(csrf),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：真实待审请求 → 200，decision 转 rejected。
    pending = _pending_export_request(client, privacy_setup)
    _login(client, privacy_setup["approver"])
    allowed = client.post(
        f"/api/v1/privacy-requests/{pending['id']}/reject",
        json={"reason": "positive control reject"},
        headers=_write_headers(_csrf(client)),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["decision"] == "rejected"


def _csrf(client) -> str:
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def test_approve_unknown_privacy_request_returns_not_found(client, privacy_setup):
    csrf = _login(client, privacy_setup["approver"])

    response = client.post(
        f"/api/v1/privacy-requests/{uuid.uuid4()}/approve",
        headers=_write_headers(csrf),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：真实待审请求 → 202，decision 转 approved（申请人≠审批人，不走自审 403）。
    pending = _pending_export_request(client, privacy_setup)
    _login(client, privacy_setup["approver"])
    allowed = client.post(
        f"/api/v1/privacy-requests/{pending['id']}/approve",
        headers=_write_headers(_csrf(client)),
    )
    assert allowed.status_code == 202, allowed.text
    body = allowed.json()["data"]
    assert body["request"]["decision"] == "approved"
