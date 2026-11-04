"""Shared pure helpers for the F11.01-A acceptance drivers."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


def require_isolated_test_database(database_url: str) -> str:
    """Return the schema only when the URL targets a disposable *_test schema."""

    schema = urlsplit(database_url).path.lstrip("/")
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    return schema


def artifact_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def python_script_command(script: Path, *args: object) -> list[str]:
    return [sys.executable, str(script), *(str(value) for value in args)]


def expected_counts(
    contacts: list[dict[str, Any]],
    variable_keys: list[str],
    fallbacks: dict[str, str | None],
) -> dict[str, Any]:
    """Derive the expected validation summary from acceptance fixture facts."""

    eligible = 0
    suppressed = 0
    errors = 0
    missing_variable_contacts: set[str] = set()
    missing_consent_contacts: set[str] = set()
    for contact in contacts:
        if contact.get("suppressed") is True:
            suppressed += 1
            continue
        if contact.get("marketing_consent") is not True:
            errors += 1
            missing_consent_contacts.add(str(contact["id"]))
            continue
        missing = [
            key
            for key in variable_keys
            if key not in contact.get("variables", {})
            and fallbacks.get(key) is None
        ]
        if missing:
            errors += 1
            missing_variable_contacts.add(str(contact["id"]))
        else:
            eligible += 1
    return {
        "eligible": eligible,
        "suppressed": suppressed,
        "errors": errors,
        "missing_variable_contacts": missing_variable_contacts,
        "missing_consent_contacts": missing_consent_contacts,
    }


def validate_result_contract(result: dict[str, Any]) -> None:
    """Assert the immutable validation-result shape without inspecting PII."""

    required = {
        "id",
        "campaign_id",
        "campaign_version",
        "config_hash",
        "validation_token",
        "expires_at",
        "eligible_count",
        "suppressed_count",
        "errors",
    }
    assert required <= set(result), f"missing result keys: {required - set(result)}"
    assert isinstance(result["eligible_count"], int)
    assert isinstance(result["suppressed_count"], int)
    assert isinstance(result["errors"], list)
    assert len(result["config_hash"]) == 64
