"""P-only runtime log read API."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identity"))
from support_fixtures import p_login as _p_login

from app.modules.identity import security as sec

_URL = "/api/v1/platform-runtime-logs"
_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "correct-password-123"
_LOCK_PATH = (
    Path(__file__).resolve().parents[3] / "contracts" / "openapi.lock.json"
)
_HANDWRITTEN_PATH = (
    Path(__file__).resolve().parents[4] / "docs" / "api" / "OPENAPI-31.json"
)


_INSTANCE = "22222222-2222-4222-8222-222222222222"


def _write_log(tmp_path: Path) -> None:
    (tmp_path / f"app-{_INSTANCE}.jsonl").write_text(
        json.dumps(
            {
                "ts": "2026-11-03T05:00:01+0000",
                "instance_id": _INSTANCE,
                "level": "INFO",
                "logger": "app.core.request_logging",
                "event": "http_access",
                "request_id": "req-1",
                "method": "GET",
                "path": "/api/v1/secret",
                "status": 200,
                "duration_ms": 12,
                "completed": True,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def test_anonymous_is_rejected(client):
    assert client.get(_URL).status_code == 401


def test_missing_permission_is_rejected(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
):
    _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=(),
    )
    assert client.get(_URL).status_code == 403


def test_authorized_returns_redacted_logs(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    _write_log(tmp_path)
    client.app.state.settings.log_dir = str(tmp_path)
    client.app.state.settings.log_output = "stdout,file"
    _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.runtime_logs.read",),
    )
    response = client.get(_URL)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    body = response.json()
    assert body["data"][0]["event"] == "http_access"
    assert body["data"][0]["metadata"]["status"] == 200
    assert body["data"][0]["instance_id"] == _INSTANCE
    assert body["data"][0]["stream"] == "app"
    assert "path" not in body["data"][0]
    assert "method" not in body["data"][0]


def test_handwritten_openapi_covers_runtime_logs():
    handwritten = json.loads(_HANDWRITTEN_PATH.read_text(encoding="utf-8"))
    runtime = json.loads(_LOCK_PATH.read_text(encoding="utf-8"))

    path = "/platform-runtime-logs"
    assert path in handwritten["paths"], path
    written = handwritten["paths"][path]["get"]
    runtime_path = runtime["paths"]["/api/v1" + path]["get"]

    assert written["security"] == [{"P": []}]
    assert runtime_path["security"] == [{"P": []}]
    assert {
        parameter["name"] for parameter in written["parameters"]
    } == {
        parameter["name"] for parameter in runtime_path["parameters"]
    }
    assert "RuntimeLogView" in handwritten["components"]["schemas"]
    assert (
        "SingleEnvelope_list_RuntimeLogView__"
        in handwritten["components"]["schemas"]
    )
    assert written["operationId"] == runtime_path["operationId"]


def test_m_s_and_k_audiences_are_rejected(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(_PASSWORD))
    make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="runtime-m",
        status="active",
    )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "runtime-m",
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert login.status_code == 200, login.text
    assert client.get(_URL).status_code == 401

    client.cookies.clear()
    client.cookies.set("wa_support_session", "not-a-support-session")
    assert client.get(_URL).status_code == 401

    client.cookies.clear()
    assert (
        client.get(
            _URL,
            headers={"Authorization": "Bearer not-a-platform-key"},
        ).status_code
        == 401
    )


def test_log_output_without_file_returns_empty_list(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    tmp_path,
):
    _write_log(tmp_path)
    client.app.state.settings.log_dir = str(tmp_path)
    client.app.state.settings.log_output = "stdout"
    _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.runtime_logs.read",),
    )
    response = client.get(_URL)
    assert response.status_code == 200, response.text
    assert response.json()["data"] == []
