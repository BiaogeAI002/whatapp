"""422 = 请求形状被校验（NEGATIVE-COVERAGE-STATUS-CRITERIA §2.6）。

判据：合法形状校验先于业务规则 -> 422 且 error.code == VALIDATION_FAILED。
覆盖 lock 里 auth 的 9 格 422：login、mfa verify/enrollments/step-up、password-resets 两个、
sessions DELETE、switch-tenant。

会话来源：本目录没有自己的 conftest，复用父目录 `validation/conftest.py` 注册的
`quick_reply_setup`（它来自 tests/integration/quick_replies/conftest.py）；
auth 这几条只要求 M 会话存在，不要求具体权限码。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def _assert_validation_failed(response, *fields: str) -> None:
    assert response.status_code == 422, response.text
    payload = response.json()
    assert payload["error"]["code"] == "VALIDATION_FAILED", payload
    details = str(payload["error"].get("details"))
    for field in fields:
        assert field in details, (field, payload)


def test_login_rejects_bad_body(client):
    bodies = [
        ({"username": "u", "password": "p"}, "tenant_code"),
        ({"tenant_code": "acme", "password": "p"}, "username"),
        ({"tenant_code": "acme", "username": "u"}, "password"),
        (
            {"tenant_code": "acme", "username": "u", "password": "p", "__unexpected_field__": 1},
            "__unexpected_field__",
        ),
    ]
    for body, field in bodies:
        response = client.post("/api/v1/auth/login", json=body, headers=ORIGIN)
        _assert_validation_failed(response, field)


def test_mfa_verify_rejects_bad_body(client):
    bodies = [
        ({"code": "123456"}, "challenge_id"),
        ({"challenge_id": "00000000-0000-4000-8000-000000000000"}, "code"),
    ]
    for body, field in bodies:
        response = client.post("/api/v1/auth/mfa/verify", json=body, headers=ORIGIN)
        _assert_validation_failed(response, field)


def test_password_reset_rejects_bad_body(client):
    bodies = [
        ({"email": "a@example.com"}, "tenant_code"),
        ({"tenant_code": "acme"}, "email"),
    ]
    for body, field in bodies:
        response = client.post("/api/v1/auth/password-resets", json=body, headers=ORIGIN)
        _assert_validation_failed(response, field)


def test_password_reset_confirm_rejects_bad_body(client):
    bodies = [
        ({"new_password": "new-password-123"}, "token"),
        ({"token": "t"}, "new_password"),
    ]
    for body, field in bodies:
        response = client.post(
            "/api/v1/auth/password-resets/confirm",
            json=body,
            headers=ORIGIN,
        )
        _assert_validation_failed(response, field)


def test_enrollment_rejects_malformed_capability(client):
    """`EnrollmentStartRequest` 是 oneOf 互斥：给一个非 UUID 的 capability 也不合法。

    注：空体（两个都不给）只报模型级错误，`details[].field` 是空串、只有 reason，
    所以这里用字段级非法值，判据仍然是「details 里点名字段」。
    """
    response = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"challenge_id": "not-a-uuid"},
        headers=ORIGIN,
    )
    _assert_validation_failed(response, "challenge_id")


def test_enrollment_confirm_id_must_be_uuid(client):
    response = client.post(
        "/api/v1/auth/mfa/enrollments/not-a-uuid/confirm",
        json={},
        headers=ORIGIN,
    )
    _assert_validation_failed(response, "enrollment_id")


def test_switch_tenant_requires_body(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/auth/switch-tenant",
        json={},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "tenant_code")


def test_mfa_step_up_requires_code(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/auth/mfa/step-up",
        json={},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "code")


def test_delete_session_id_must_be_uuid(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.delete(
        "/api/v1/auth/sessions/not-a-uuid",
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "session_id")
