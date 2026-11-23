"""Compare implemented OpenAPI operations with the handwritten contract."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

HTTP_METHODS = frozenset(
    {"get", "put", "post", "delete", "patch", "head", "options", "trace"}
)
_PATH_PARAMETER = re.compile(r"\{[^{}]+\}")


@dataclass(frozen=True, order=True)
class OperationKey:
    method: str
    path: str


@dataclass(frozen=True)
class CoverageReport:
    missing_operations: frozenset[OperationKey]
    document_only_operations: frozenset[OperationKey]

    @property
    def is_clean(self) -> bool:
        return not self.missing_operations and not self.document_only_operations


def load_document(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def document_base_path(document: dict[str, Any]) -> str:
    servers = document.get("servers", [])
    if not isinstance(servers, list):
        raise ValueError("servers must be an array")
    for server in servers:
        if not isinstance(server, dict):
            continue
        url = server.get("url")
        if not isinstance(url, str):
            continue
        path = urlsplit(url).path.rstrip("/")
        if path:
            return path
    return ""


def normalize_path(path: str, base_path: str = "") -> str:
    if base_path:
        if path == base_path:
            path = "/"
        elif path.startswith(f"{base_path}/"):
            path = path[len(base_path) :]
    return _PATH_PARAMETER.sub("{}", path) or "/"


def operation_inventory(
    document: dict[str, Any],
) -> dict[OperationKey, tuple[str, dict[str, Any]]]:
    base_path = document_base_path(document)
    inventory: dict[OperationKey, tuple[str, dict[str, Any]]] = {}
    paths = document.get("paths", {})
    if not isinstance(paths, dict):
        raise ValueError("paths must be an object")
    for path, path_item in paths.items():
        if not isinstance(path, str):
            raise ValueError("path keys must be strings")
        if not isinstance(path_item, dict):
            raise ValueError(f"path item {path} must be an object")
        for raw_method, operation in path_item.items():
            if not isinstance(raw_method, str):
                raise ValueError(f"operation keys for {path} must be strings")
            method = raw_method.lower()
            if method not in HTTP_METHODS:
                continue
            if not isinstance(operation, dict):
                raise ValueError(f"{raw_method} {path} must be an object")
            key = OperationKey(method.upper(), normalize_path(path, base_path))
            if key in inventory:
                raise ValueError(
                    f"duplicate normalized operation: {key.method} {key.path}"
                )
            inventory[key] = (path, operation)
    return inventory


def compare_operations(
    runtime: dict[str, Any],
    document: dict[str, Any],
) -> CoverageReport:
    runtime_operations = set(operation_inventory(runtime))
    document_operations = set(operation_inventory(document))
    return CoverageReport(
        missing_operations=frozenset(runtime_operations - document_operations),
        document_only_operations=frozenset(document_operations - runtime_operations),
    )


def _iter_refs(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str):
            yield ref
        for child in value.values():
            yield from _iter_refs(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_refs(child)


def _resolve_pointer(document: dict[str, Any], ref: str) -> bool:
    if not ref.startswith("#/"):
        return True
    current: Any = document
    for escaped in ref[2:].split("/"):
        token = escaped.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or token not in current:
            return False
        current = current[token]
    return True


def dangling_internal_refs(document: dict[str, Any]) -> frozenset[str]:
    return frozenset(
        ref
        for ref in _iter_refs(document)
        if ref.startswith("#/") and not _resolve_pointer(document, ref)
    )
