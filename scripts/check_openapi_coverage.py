"""Fail when handwritten OpenAPI coverage differs from the runtime lock."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.openapi_contract import (  # noqa: E402
    OperationKey,
    compare_operations,
    dangling_internal_refs,
    load_document,
    missing_schema_closure,
    operation_inventory,
)

DEFAULT_RUNTIME = ROOT / "Service/contracts/openapi.lock.json"
DEFAULT_DOCUMENT = ROOT / "docs/api/OPENAPI-31.json"


def _print_operations(
    label: str,
    operations: Iterable[OperationKey],
) -> None:
    for operation in sorted(operations):
        print(f"{label}: {operation.method} {operation.path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Check documented operations, schema closure and internal refs "
            "without modifying files."
        )
    )
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--document", type=Path, default=DEFAULT_DOCUMENT)
    args = parser.parse_args(argv)

    runtime = load_document(args.runtime)
    document = load_document(args.document)
    report = compare_operations(runtime, document)
    missing_schemas = missing_schema_closure(runtime, document)
    dangling_refs = dangling_internal_refs(document)

    _print_operations("missing runtime operation", report.missing_operations)
    _print_operations("document-only operation", report.document_only_operations)
    for name in sorted(missing_schemas):
        print(f"missing schema: {name}")
    for ref in sorted(dangling_refs):
        print(f"dangling ref: {ref}")

    if report.missing_operations:
        print(f"coverage failed: {len(report.missing_operations)} missing operations")
    if report.document_only_operations:
        print(
            "coverage failed: "
            f"{len(report.document_only_operations)} document-only operations"
        )
    if missing_schemas:
        print(f"coverage failed: {len(missing_schemas)} missing schemas")
    if dangling_refs:
        print(f"coverage failed: {len(dangling_refs)} dangling internal refs")
    if not report.is_clean or missing_schemas or dangling_refs:
        return 1

    operation_count = len(operation_inventory(document))
    schema_count = len(
        document.get("components", {}).get("schemas", {})
    )
    print(
        "openapi coverage ok (handwritten docs/api/OPENAPI-31.json): "
        f"{operation_count} operations, {schema_count} schemas"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
