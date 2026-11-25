"""F06.02B attachment and message view contracts stay three-source aligned."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.main import create_app

LOCK_PATH = Path(__file__).resolve().parents[3] / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = (
    Path(__file__).resolve().parents[4] / "docs" / "api" / "OPENAPI-31.json"
)
ATTACHMENT_PATHS = {
    "runtime": "/api/v1/messages/{id}/attachment-tickets",
    "lock": "/api/v1/messages/{id}/attachment-tickets",
    "handwritten": "/messages/{id}/attachment-tickets",
}
EXPECTED_ATTACHMENT_RESPONSES = {
    "200",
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


def _schema(source: str) -> dict[str, Any]:
    if source == "runtime":
        return create_app(Settings(app_env="test")).openapi()
    if source == "handwritten":
        return json.loads(HANDWRITTEN_PATH.read_text(encoding="utf-8"))
    return json.loads(LOCK_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("source", ["runtime", "lock", "handwritten"])
def test_attachment_ticket_response_contract_matches(source: str):
    schema = _schema(source)
    operation = schema["paths"][ATTACHMENT_PATHS[source]]["post"]
    responses = operation["responses"]

    assert set(responses) == EXPECTED_ATTACHMENT_RESPONSES
    rate_limit = (
        schema["components"]["responses"]["Err429"]
        if source == "handwritten"
        else responses["429"]
    )
    assert rate_limit["headers"]["Retry-After"]["schema"] == {"type": "integer"}
    success = responses["200"]["content"]["application/json"]["schema"]
    if source == "handwritten":
        assert (
            success["properties"]["data"]["$ref"]
            == "#/components/schemas/DownloadTicketView"
        )
    else:
        assert success["$ref"] == "#/components/schemas/SingleEnvelope_DownloadTicketView_"


@pytest.mark.parametrize("name", ["MessageView", "MessageAttachmentView"])
def test_attachment_schema_shape_matches_three_sources(name: str):
    schemas = {
        source: _schema(source)["components"]["schemas"][name]
        for source in ("runtime", "lock", "handwritten")
    }
    required = {source: set(value["required"]) for source, value in schemas.items()}
    properties = {
        source: set(value["properties"]) for source, value in schemas.items()
    }
    assert required["runtime"] == required["lock"] == required["handwritten"]
    assert properties["runtime"] == properties["lock"] == properties["handwritten"]
