"""M-face transport guards and response branches without database access."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Response
from starlette.requests import Request

from app.core.config import Settings
from app.core.errors import AUTH_REQUIRED, FORBIDDEN, INVALID_REQUEST
from app.modules.identity import api, schemas, security, service


def _request(
    *,
    origin: str | None = "http://testserver",
    cookie: str | None = None,
    host: str = "testserver",
    origin_host: str | None = None,
    app_env: str = "test",
    client_host: str = "127.0.0.1",
):
    headers = [(b"host", host.encode())]
    if origin is not None:
        headers.append((b"origin", origin.encode()))
    if origin_host is not None:
        headers.append((b"x-wa-origin-host", origin_host.encode()))
    if cookie is not None:
        headers.append((b"cookie", f"{api.SESSION_COOKIE}={cookie}".encode()))
    app = FastAPI()
    app.state.settings = (
        SimpleNamespace(app_env=app_env)
        if app_env == "production"
        else Settings(app_env=app_env, secret_key="signing-key")
    )
    return Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": headers,
            "server": ("testserver", 80),
            "client": (client_host, 1),
            "app": app,
        }
    )


def _assert_service_error(code: str, callback):
    with pytest.raises(service.ServiceError) as caught:
        callback()
    assert caught.value.code == code


def test_same_origin_rejects_missing_malformed_and_decorated_origins():
    assert api.same_origin(_request(origin=None)) is False
    assert api.same_origin(_request(origin="http://[")) is False
    assert api.same_origin(_request(origin="http://testserver/path")) is False
    assert api.same_origin(_request(origin="http://testserver?x=1")) is False
    assert api.same_origin(_request(origin="http://testserver/#fragment")) is False
    assert api.same_origin(_request(origin="http://TESTSERVER")) is True


def test_dev_proxy_origin_host_is_only_a_non_production_local_proxy_bridge():
    assert api.same_origin(
        _request(
            origin="http://127.0.0.1:5173",
            host="127.0.0.1:8100",
            origin_host="127.0.0.1:5173",
        )
    ) is True
    assert api.same_origin(
        _request(
            origin="http://127.0.0.1:5173",
            host="127.0.0.1:8100",
            origin_host="127.0.0.1:5173",
            app_env="production",
        )
    ) is False
    assert api.same_origin(
        _request(
            origin="http://127.0.0.1:5173",
            host="127.0.0.1:8100",
            origin_host="127.0.0.1:5173",
            client_host="192.0.2.10",
        )
    ) is False


def test_csrf_and_actor_fail_closed_for_cross_origin_and_invalid_session(monkeypatch):
    _assert_service_error(
        FORBIDDEN,
        lambda: api.check_csrf(_request(origin="https://attacker.invalid"), "session-id"),
    )
    monkeypatch.setattr(service, "session_view", lambda _token: None)
    _assert_service_error(
        AUTH_REQUIRED,
        lambda: api._actor(_request(cookie="invalid-token")),
    )


def test_login_rejects_unapproved_captcha_and_missing_challenge_expiry(monkeypatch):
    captcha_login = schemas.LoginRequest(
        tenant_code="acme",
        username="mira",
        password="secret",
        captcha={"id": str(uuid.uuid4()), "answer": "ABC123"},
    )
    _assert_service_error(
        INVALID_REQUEST,
        lambda: api.login(captcha_login, _request(), Response()),
    )

    monkeypatch.setattr(
        service,
        "login_tenant",
        lambda *_args: service.LoginResult("mfa", challenge_id=str(uuid.uuid4())),
    )
    normal_login = schemas.LoginRequest(
        tenant_code="acme", username="mira", password="secret"
    )
    with pytest.raises(RuntimeError, match="missing expires_at"):
        api.login(normal_login, _request(), Response())


def test_challenge_login_response_distinguishes_mfa_and_enrollment(monkeypatch):
    expires_at = datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=5)
    challenge_id = str(uuid.uuid4())
    body = schemas.LoginRequest(tenant_code="acme", username="mira", password="secret")

    for kind, expected_field, absent_field in (
        ("mfa", "challenge_id", "enrollment_challenge_id"),
        ("enrollment", "enrollment_challenge_id", "challenge_id"),
    ):
        monkeypatch.setattr(
            service,
            "login_tenant",
            lambda *_args, kind=kind: service.LoginResult(
                kind, challenge_id=challenge_id, expires_at=expires_at
            ),
        )
        response = Response()
        result = api.login(body, _request(), response)
        assert response.status_code == 202
        assert result["data"][expected_field] == challenge_id
        assert result["data"][absent_field] is None


def test_csrf_rejects_non_ascii_token_as_403_not_500():
    # 非 ASCII 头值会让 compare_digest(str,str) 抛 TypeError 走兜底 500；
    # 语义应是校验失败 403（fail-closed 不变，只是错误级别正确）。
    # Origin 必须合法：否则在 Origin 检查处就 403，用例测不到比较分支。
    app = FastAPI()
    app.state.settings = Settings(app_env="test", secret_key="signing-key")
    scope = {
        "type": "http",
        "method": "POST",
        "scheme": "http",
        "path": "/",
        "headers": [
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"x-csrf-token", "令牌-非ascii".encode()),
        ],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 1),
        "app": app,
    }
    _assert_service_error(
        FORBIDDEN,
        lambda: api.check_csrf(Request(scope), "session-id"),
    )


def test_mfa_and_enrollment_guards_reject_cross_origin_and_unsupported_change():
    _assert_service_error(
        FORBIDDEN,
        lambda: api.mfa_verify(
            schemas.MfaVerifyRequest(challenge_id=uuid.uuid4(), code="123456"),
            _request(origin="https://attacker.invalid"),
            Response(),
        ),
    )
    _assert_service_error(
        security.STATE_CONFLICT,
        lambda: api.start_enrollment(
            schemas.EnrollmentStartRequest(challenge_id=uuid.uuid4()),
            _request(),
            Response(),
        ),
    )
    _assert_service_error(
        FORBIDDEN,
        lambda: api.confirm_enrollment(
            uuid.uuid4(),
            schemas.EnrollmentConfirmRequest(code="123456"),
            _request(origin="https://attacker.invalid"),
            Response(),
        ),
    )
