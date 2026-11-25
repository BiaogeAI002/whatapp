"""人工补账成功响应的运行时与锁定 OpenAPI 头契约。"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.main import create_app

LOCK_PATH = Path(__file__).resolve().parents[3] / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = Path(__file__).resolve().parents[4] / "docs" / "api" / "OPENAPI-31.json"
RECONCILIATION_PATHS = {
    "runtime": "/api/v1/messages/{id}/reconciliation",
    "lock": "/api/v1/messages/{id}/reconciliation",
    "handwritten": "/messages/{id}/reconciliation",
}
EXPECTED_ERROR_RESPONSES = {
    "400",
    "401",
    "403",
    "404",
    "409",
    "422",
    "428",
    "429",
    "500",
    "503",
}


def _load_schema(source: str) -> dict[str, Any]:
    if source == "runtime":
        return create_app(Settings(app_env="test")).openapi()
    if source == "handwritten":
        return json.loads(HANDWRITTEN_PATH.read_text(encoding="utf-8"))
    return json.loads(LOCK_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("source", ["runtime", "lock", "handwritten"])
def test_manual_reconciliation_success_declares_response_headers(source: str):
    schema = _load_schema(source)
    operation = schema["paths"][RECONCILIATION_PATHS[source]]["post"]
    responses = operation["responses"]
    success = responses["200"]

    assert set(success["headers"]) == {"ETag", "Cache-Control"}
    assert success["headers"]["ETag"]["schema"] == {"type": "string"}
    assert success["headers"]["Cache-Control"]["schema"] == {"type": "string"}
    if source == "handwritten":
        assert (
            success["content"]["application/json"]["schema"]["properties"]["data"]["$ref"]
            == "#/components/schemas/MessageReconciliationResult"
        )
    else:
        assert (
            success["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/SingleEnvelope_MessageReconciliationResult_"
        )
    assert set(responses) == {"200"} | EXPECTED_ERROR_RESPONSES
    rate_limit = (
        schema["components"]["responses"]["Err429"]
        if source == "handwritten"
        else responses["429"]
    )
    assert rate_limit["headers"]["Retry-After"]["schema"] == {"type": "integer"}
