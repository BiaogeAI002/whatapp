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
    return _operation_inventory(document, document_base_path(document))


def _operation_inventory(
    document: dict[str, Any],
    base_path: str,
) -> dict[OperationKey, tuple[str, dict[str, Any]]]:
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
    base_path = document_base_path(document)
    runtime_operations = set(_operation_inventory(runtime, base_path))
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


def relative_path(path: str, base_path: str) -> str:
    if base_path and path == base_path:
        return "/"
    if base_path and path.startswith(f"{base_path}/"):
        return path[len(base_path) :]
    return path


def _schema_refs(value: Any) -> Iterator[str]:
    prefix = "#/components/schemas/"
    for ref in _iter_refs(value):
        if ref.startswith(prefix):
            encoded_name = ref[len(prefix) :]
            yield encoded_name.replace("~1", "/").replace("~0", "~")


def _document_schemas(
    document: dict[str, Any],
    label: str,
) -> dict[str, Any]:
    components = document.get("components", {})
    if not isinstance(components, dict):
        raise ValueError(f"{label} components must be an object")
    schemas = components.get("schemas", {})
    if not isinstance(schemas, dict):
        raise ValueError(f"{label} components.schemas must be an object")
    return schemas


def missing_schema_closure(
    runtime: dict[str, Any],
    document: dict[str, Any],
) -> frozenset[str]:
    base_path = document_base_path(document)
    runtime_operations = _operation_inventory(runtime, base_path)
    document_operations = set(operation_inventory(document))
    runtime_schemas = _document_schemas(runtime, "runtime")
    document_schemas = _document_schemas(document, "document")

    pending: list[str] = []
    for key in runtime_operations.keys() - document_operations:
        _, operation = runtime_operations[key]
        pending.extend(_schema_refs(operation))

    needed: set[str] = set()
    while pending:
        name = pending.pop()
        if name in needed or name in document_schemas:
            continue
        schema = runtime_schemas.get(name)
        if schema is None:
            raise ValueError(f"runtime schema reference not found: {name}")
        needed.add(name)
        pending.extend(_schema_refs(schema))
    return frozenset(needed)


def synchronized_document(
    runtime: dict[str, Any],
    document: dict[str, Any],
) -> dict[str, Any]:
    report = compare_operations(runtime, document)
    if report.document_only_operations:
        document_only = sorted(report.document_only_operations)[0]
        raise ValueError(
            "document-only operation: "
            f"{document_only.method} {document_only.path}"
        )

    synchronized = json.loads(json.dumps(document))
    runtime_base = document_base_path(document)
    runtime_operations = _operation_inventory(runtime, runtime_base)
    document_keys = set(operation_inventory(document))
    paths = synchronized.setdefault("paths", {})
    if not isinstance(paths, dict):
        raise ValueError("document paths must be an object")

    for key in sorted(runtime_operations.keys() - document_keys):
        runtime_path, operation = runtime_operations[key]
        document_path = relative_path(runtime_path, runtime_base)
        path_item = paths.setdefault(document_path, {})
        if not isinstance(path_item, dict):
            raise ValueError(
                f"document path item {document_path} must be an object"
            )
        path_item[key.method.lower()] = json.loads(json.dumps(operation))

    schemas = (
        synchronized.setdefault("components", {})
        .setdefault("schemas", {})
    )
    if not isinstance(schemas, dict):
        raise ValueError("document components.schemas must be an object")
    runtime_schemas = _document_schemas(runtime, "runtime")
    for name in sorted(missing_schema_closure(runtime, document)):
        schemas[name] = json.loads(json.dumps(runtime_schemas[name]))
    return synchronized
