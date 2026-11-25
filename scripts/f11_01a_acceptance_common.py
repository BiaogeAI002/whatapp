"""Shared pure helpers for the F11.01-A acceptance drivers."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

SEED_TTL = 30 * 60  # Seconds; across browser processes, not a refreshable lease.


def tenant_pair(seed: dict) -> tuple[str, str]:
    try:
        primary, isolated = (
            str(UUID(seed[role]["tenant_id"])) for role in ("primary", "isolated")
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError("fixture requires valid tenant IDs") from None
    if primary == isolated:
        raise ValueError("fixture requires distinct tenant IDs")
    return primary, isolated


def _trusted_root(root: Path) -> None:
    # A private leaf can still be renamed if another user controls its parent.
    for parent in (root, *root.parents):
        st = parent.lstat()
        if (
            not stat.S_ISDIR(st.st_mode)
            or st.st_uid not in {0, os.getuid()}
            or (st.st_mode & 0o022 and not st.st_mode & stat.S_ISVTX)
        ):
            raise ValueError("unsafe fixture handoff parent")


def save_seed(seed: dict, root: Path | None = None) -> Path:
    tenant_pair(seed)
    root = (root or Path(tempfile.gettempdir())).resolve(strict=True)
    _trusted_root(root)
    blob = json.dumps({"expires_at": int(time.time()) + SEED_TTL, "seed": seed})
    directory = Path(tempfile.mkdtemp(prefix="f11-seed-", dir=root)).resolve()
    path = directory / "seed.json"
    try:
        with os.fdopen(
            os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
        ) as f:
            f.write(blob)
    except BaseException:
        path.unlink(missing_ok=True)
        directory.rmdir()
        raise
    return path


def _check_seed_path(path: Path) -> None:
    _trusted_root(path.parent.parent)
    directory, entry = path.parent.lstat(), path.lstat()
    if (
        path != path.resolve()
        or path.name != "seed.json"
        or not path.parent.name.startswith("f11-seed-")
        or not stat.S_ISDIR(directory.st_mode)
        or stat.S_IMODE(directory.st_mode) != 0o700
        or not stat.S_ISREG(entry.st_mode)
        or stat.S_IMODE(entry.st_mode) != 0o600
        or entry.st_nlink != 1
        or directory.st_uid != os.getuid()
        or entry.st_uid != os.getuid()
    ):
        raise ValueError("expected a private fixture handoff")


def remove_seed(path: Path) -> None:
    _check_seed_path(path)
    path.unlink()
    path.parent.rmdir()  # Never recursively remove unrelated entries.


def load_seed(path: Path) -> dict:
    _check_seed_path(path)
    with path.open() as f:
        handoff = json.load(f)
    if (
        type(handoff.get("expires_at")) is not int
        or handoff["expires_at"] <= time.time()
    ):
        remove_seed(path)
        raise ValueError("fixture handoff expired")
    tenant_pair(handoff["seed"])
    return handoff["seed"]


def require_object_isolation(primary: int, isolated: int) -> None:
    if (primary, isolated) != (1, 0):
        raise AssertionError("campaign object isolation check failed")


def validation_evidence(result: dict) -> dict:
    counts = {key: result[key] for key in ("eligible_count", "suppressed_count")}
    if not all(type(value) is int and value >= 0 for value in counts.values()):
        raise ValueError("invalid validation counts")
    known = {"CONSENT_MISSING", "VARIABLE_MISSING"}
    return {
        **counts,
        "error_codes": [
            error["code"] if error.get("code") in known else "OTHER"
            for error in result["errors"]
        ],
    }


def require_isolated_test_database(database_url: str | None) -> str:
    """Reject missing URLs before parsing; never echo connection credentials."""

    if not database_url or not database_url.strip():
        raise SystemExit("DATABASE_URL is required")
    url = urlsplit(database_url)
    schema = url.path.removeprefix("/")
    if (
        url.scheme.split("+")[0] != "mysql"
        or not schema.endswith("_test")
        or "/" in schema
    ):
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
            if key not in contact.get("variables", {}) and fallbacks.get(key) is None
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
