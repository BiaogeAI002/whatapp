"""F11.01-A validation token signing contract."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta

import pytest

from app.modules.campaigns import validation as campaign_validation
from app.modules.campaigns.validation import validation_token
from app.modules.identity.services.common import ServiceError


def test_validation_token_is_deterministic_hmac_bound_to_all_fences(monkeypatch):
    secret = "f11-validation-unit-secret"
    monkeypatch.setenv("SECRET_KEY", secret)
    expires_at = datetime(2026, 11, 3, 0, 15)
    values = {
        "validation_id": "00000000-0000-4000-8000-000000000010",
        "campaign_id": "00000000-0000-4000-8000-000000000020",
        "campaign_version": 3,
        "config_hash": "a" * 64,
        "expires_at": expires_at,
    }

    token = validation_token(**values)
    payload, signature = token.rsplit(".", 1)
    expected = hmac.new(
        secret.encode(),
        payload.encode(),
        hashlib.sha256,
    ).hexdigest()
    assert hmac.compare_digest(signature, expected)
    assert token == validation_token(**values)
    decoded = json.loads(payload)
    assert {
        "campaign_id": decoded["campaign_id"],
        "campaign_version": decoded["campaign_version"],
        "config_hash": decoded["config_hash"],
    } == {
        "campaign_id": values["campaign_id"],
        "campaign_version": values["campaign_version"],
        "config_hash": values["config_hash"],
    }

    variants = (
        {**values, "validation_id": "00000000-0000-4000-8000-000000000011"},
        {**values, "campaign_id": "00000000-0000-4000-8000-000000000021"},
        {**values, "campaign_version": 4},
        {**values, "config_hash": "b" * 64},
        {**values, "expires_at": expires_at + timedelta(seconds=1)},
    )
    assert all(validation_token(**variant) != token for variant in variants)


def test_process_next_validation_continues_after_stale_generation(monkeypatch):
    stale = ("tenant", "job-stale", "campaign-1", 1, 1)
    fresh = ("tenant", "job-fresh", "campaign-2", 1, 2)
    claims = iter((stale, fresh))
    processed = []
    monkeypatch.setattr(
        campaign_validation,
        "_claim_next_validation",
        lambda: next(claims, None),
    )
    monkeypatch.setattr(
        campaign_validation,
        "_process_claimed_validation",
        lambda claim: processed.append(claim) or claim == fresh,
    )

    assert campaign_validation.process_next_campaign_validation() is True
    assert processed == [stale, fresh]


def test_validation_token_without_signing_secret_maps_to_503(monkeypatch, tmp_path):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    # validation_token() 内部构造 Settings()，会读取当前工作目录的 .env；
    # 切到空目录，避免开发机上真实存在的 Service/.env 把密钥补回来，导致用例只依赖 cwd 而假绿。
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ServiceError) as exc_info:
        validation_token(
            validation_id="00000000-0000-4000-8000-000000000030",
            campaign_id="00000000-0000-4000-8000-000000000040",
            campaign_version=1,
            config_hash="c" * 64,
            expires_at=datetime(2026, 11, 3, 0, 15),
        )
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "SERVICE_UNAVAILABLE"
