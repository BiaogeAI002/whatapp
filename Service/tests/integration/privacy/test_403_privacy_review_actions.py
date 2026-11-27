"""F21 403 权限门：privacy-requests 的 export / reject 两格（perm 类）。

门清单（动手前逐道读过 handler，口径见 NEGATIVE-COVERAGE-403-BACKLOG.md §7.4）：

  POST /privacy-requests/{id}/reject（privacy/api.py:171-179）
    M_SESSION 依赖 → _actor(401) → _require_permission("privacy.approve", 403)
    → check_csrf(403：缺 Origin / 缺 token / 同源不符) → _if_match_version(428 缺头 / 400 非法)
    → service.reject_request(404 不存在 / 409 版本或状态冲突)
  GET /privacy-requests/{id}/export（privacy/api.py:237-244）
    M_SESSION 依赖 → _actor(401) → _require_permission("privacy.review", 403)
    → service.get_export_request(404 不存在 / 409 不是导出或未入队)

本文件绕开了哪几道：

* 401 认证门：用同租户真实成员 reader（零权限码，登录直接 200 发会话），不是未认证请求。
* 422 参数门：reject 带合法 RejectPrivacyRequest（reason 1..500）；两格用的都是同租户、
  由 requester 真实发起的待审 export 请求 id，不是随机 UUID、不是外租户对象。
* reject 的 CSRF / If-Match 门在目标权限门**之后**：这里故意带齐（Origin + 会话 CSRF
  token + `If-Match: "1"`）。带齐不是为了“碰运气”，而是为了让 RED 落在 200——摘掉权限门后
  这个请求会真的被拒掉，签名是 `assert 200 == 403`，而不是又撞在第二道 403 上。
* export 无 body / CSRF / If-Match；摘掉权限门后落到 409「隐私导出尚未进入执行队列」，
  那是业务门，不是第二道 403。

两格都是 perm 类：403 的替代解释已被「同租户、同一真实对象、只差一个权限码」排除，
按 §7.1 允许只断状态码；这里仍同时断 code / message（免费且更硬）。
"""

import uuid

import pyotp

from tests.integration.privacy.conftest import PASSWORD

ORIGIN = {"Origin": "http://testserver"}


def _login(client, actor) -> str:
    """登录并返回该会话的 CSRF token；零权限成员走 200，有权限码走 202 + MFA。"""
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
    """用 requester（有 privacy.review）在同租户发起一条真实的待审 export 请求。"""
    csrf = _login(client, setup["requester"])
    created = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": setup["contact_id"],
            "action": "export",
            "reason": "synthetic 403 negative request",
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"privacy-403-{uuid.uuid4()}",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert response.json()["error"]["message"] == "权限不足"


def test_reject_without_privacy_approve_is_forbidden(client, privacy_setup):
    request = _pending_export_request(client, privacy_setup)
    csrf = _login(client, privacy_setup["reader"])
    denied = client.post(
        f"/api/v1/privacy-requests/{request['id']}/reject",
        json={"reason": "synthetic reject without privacy.approve"},
        headers={**ORIGIN, "X-CSRF-Token": csrf, "If-Match": '"1"'},
    )
    _assert_forbidden(denied)

    # 权限门在写路径之前：被拒的不是“改到一半”，请求仍是 pending、版本仍是 1。
    _login(client, privacy_setup["requester"])
    still = client.get(f"/api/v1/privacy-requests/{request['id']}", headers=ORIGIN)
    assert still.status_code == 200, still.text
    assert still.json()["data"]["decision"] == "pending"
    assert still.json()["data"]["version"] == 1
    assert still.headers["etag"] == '"1"'


def test_export_without_privacy_review_is_forbidden(client, privacy_setup):
    request = _pending_export_request(client, privacy_setup)
    _login(client, privacy_setup["reader"])
    denied = client.get(
        f"/api/v1/privacy-requests/{request['id']}/export",
        headers=ORIGIN,
    )
    _assert_forbidden(denied)
