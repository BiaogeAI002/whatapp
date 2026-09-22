import pytest

from app.contracts.schemas import (
    IDEMPOTENCY_KEY_HEADER,
    ErrorEnvelope,
    HealthStatus,
    Page,
    VersionInfo,
)
from app.modules.identity.schemas import EnrollmentStartRequest


def test_error_envelope_shape():
    body = ErrorEnvelope(code="internal", message="内部错误", request_id="r1").model_dump()
    assert body == {"code": "internal", "message": "内部错误", "details": None, "request_id": "r1"}


def test_page_shape():
    body = Page[int](items=[1, 2], total=42, page=2, page_size=20).model_dump()
    assert body == {"items": [1, 2], "total": 42, "page": 2, "page_size": 20}


def test_version_info_defaults():
    body = VersionInfo().model_dump()
    assert body == {"service_version": "0.1.0", "api_version": "0.3.0"}


def test_health_status_defaults():
    assert HealthStatus().model_dump() == {"status": "ok"}


def test_idempotency_header_name():
    assert IDEMPOTENCY_KEY_HEADER == "Idempotency-Key"


def test_enrollment_start_requires_exactly_one_capability():
    import uuid

    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="exactly one challenge ID"):
        EnrollmentStartRequest()
    with pytest.raises(ValidationError, match="exactly one challenge ID"):
        EnrollmentStartRequest(
            challenge_id=uuid.uuid4(),
            enrollment_challenge_id=uuid.uuid4(),
        )
    assert EnrollmentStartRequest(challenge_id=uuid.uuid4()).challenge_id is not None
