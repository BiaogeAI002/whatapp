"""Small core boundary branches that must fail closed without external services."""

import uuid

import pytest
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app import db
from app.core.config import Settings
from app.core.db_types import UUIDBinary
from app.main import create_app


def _production_settings(**overrides):
    values = {
        "app_env": "production",
        "secret_key": "secret",
        "database_url": "mysql+pymysql://u:p@h/db",
        "files_private_dir": "/srv/wa/private-files",
        "mfa_encryption_keys": {"active": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
        "mfa_active_key_id": "active",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_rejects_invalid_base64_key_id_and_key_length():
    with pytest.raises(ValidationError, match="URL-safe base64"):
        _production_settings(mfa_encryption_keys={"active": "not-a-key!"})
    with pytest.raises(ValidationError, match="keys must be 256 bits"):
        _production_settings(
            mfa_encryption_keys={"BAD_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
            mfa_active_key_id="BAD_KEY",
        )
    with pytest.raises(ValidationError, match="keys must be 256 bits"):
        _production_settings(
            mfa_encryption_keys={"active": base64_key(b"short")},
        )


def base64_key(value: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def test_production_signing_secret_property_still_fails_closed_when_constructed_directly():
    settings = Settings.model_construct(app_env="production", secret_key=None)
    with pytest.raises(ValueError, match="production requires secret_key"):
        _ = settings.signing_secret


def test_uuid_binary_handles_none_raw_bytes_uuid_objects_and_results():
    codec = UUIDBinary()
    raw_uuid = uuid.uuid4()
    raw_bytes = raw_uuid.bytes

    assert codec.process_bind_param(None, None) is None
    assert codec.process_bind_param(raw_bytes, None) == raw_bytes
    assert codec.process_bind_param(bytearray(raw_bytes), None) == raw_bytes
    assert codec.process_bind_param(raw_uuid, None) == raw_bytes
    assert codec.process_bind_param(str(raw_uuid), None) == raw_bytes
    assert codec.process_result_value(None, None) is None
    assert codec.process_result_value(raw_bytes, None) == str(raw_uuid)


def test_db_session_fails_without_url_and_reuses_cached_factory(monkeypatch):
    monkeypatch.setattr(db, "_engine", None)
    monkeypatch.setattr(db, "_session_factory", None)
    monkeypatch.setattr("app.core.config.Settings", lambda: type("S", (), {"database_url": None})())
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        db.session()

    sentinel = object()
    monkeypatch.setattr(db, "_session_factory", lambda: sentinel)
    assert db.session() is sentinel


def test_production_app_does_not_install_development_cors_middleware():
    app = create_app(_production_settings())
    assert not any(middleware.cls is CORSMiddleware for middleware in app.user_middleware)
