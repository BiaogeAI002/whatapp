"""P-only runtime log read API."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identity"))
from support_fixtures import p_login as _p_login

_URL = "/api/v1/platform-runtime-logs"


def _write_log(tmp_path: Path) -> None:
    (tmp_path / "app.jsonl").write_text(
        json.dumps(
            {
                "ts": "2026-11-03T05:00:01+0000",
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
    assert "path" not in body["data"][0]
    assert "method" not in body["data"][0]
