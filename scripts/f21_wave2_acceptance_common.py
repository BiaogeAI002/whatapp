"""Shared helpers for F21 Wave-2 combined acceptance drivers."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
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
