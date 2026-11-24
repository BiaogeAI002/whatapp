# AUD-04 OpenAPI Coverage Implementation Plan

> **Rebaseline note (2026-11-23):** This plan was frozen against `722a0da`
> (42 missing operations / 52 schemas; expected 175 / 249). The current-main
> rebaseline actuals are **40 missing / 48** and **203 / 253 final**; see
> `docs/delivery/AUD04-OPENAPI-COVERAGE.md`. The fast CI file is
> `.github/workflows/ci.yml`; `ci-fast.yml` below is a historical name.
> Counts and expected outputs below are historical and superseded by the
> delivery record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the handwritten OpenAPI document cover every implemented HTTP operation, while preserving reviewed documentation-only semantics and failing CI on future path, method, schema or `$ref` drift.

**Architecture:** Add standard-library tooling that compares the runtime OpenAPI lock with the handwritten `docs/api/OPENAPI-31.json` after normalizing the documented server base path and path-parameter names. Generate the missing implemented operation/schema closure once, then lock the resulting auth and success-response surface with repository snapshot tests and run the coverage checker in fast and full CI.

**Tech Stack:** Python 3.12 standard library, JSON, unittest, pytest, Makefile, GitHub Actions, pnpm, openapi-typescript.

## Global Constraints

- Do not add, remove or change a product endpoint, permission, response shape, database model or runtime behavior.
- `Service/contracts/openapi.lock.json` is the implementation-shape source; do not edit it unless a runtime operation actually changes.
- Preserve the richer hand-written descriptions and schemas already present in `docs/api/OPENAPI-31.json`.
- The document server URL is `https://placeholder-service-placeholder.invalid/api/v1`; document paths are relative to `/api/v1`, except `/health` and `/version`.
- Path parameter names may differ between documents and runtime; compare normalized `{}` placeholders, but copy the runtime path spelling when adding a missing operation.
- A successful gate requires zero missing runtime operations, zero document-only operations, zero missing schema dependencies and zero dangling internal `$ref`s.
- The baseline debt is exactly 42 runtime operations and 52 transitively referenced schemas missing from the handwritten document.
- The expected implemented surface after completion is 175 operations and 249 schemas.
- Root `scripts/` code uses the Python standard library only and does not contact the network.
- Do not treat copied FastAPI descriptions as permission/error/security review. Task 4 must independently lock P-only and M-only surfaces plus success DTO references.
- Do not merge or push `main`; this plan produces an independently reviewable branch.
- Do not mark REV-003 passed merely because local coverage is green. GPT/independent review remains a separate status.

## Baseline Inventory

The missing operations are:

```text
DELETE /announcements/{id}
DELETE /files/{id}
GET /announcements
GET /announcements/organizations
GET /announcements/{id}
GET /audit-logs
GET /contact-imports/files/{file_id}/columns
GET /dictionaries
GET /dictionaries/{id}
GET /exports/{id}
GET /file-downloads/{ticket}
GET /files
GET /files/{id}
GET /health
GET /jobs
GET /notification-logs/{notification_id}
GET /platform-jobs
GET /platform-jobs/{id}
GET /privacy-requests
GET /privacy-requests/{request_id}
GET /privacy-requests/{request_id}/erase
GET /privacy-requests/{request_id}/export
GET /version
HEAD /file-downloads/{ticket}
PATCH /announcements/{id}
PATCH /dictionaries/{id}
POST /announcements
POST /contact-imports
POST /dictionaries
POST /exports
POST /exports/{id}/download-tickets
POST /files/upload-intents
POST /files/{id}/complete
POST /files/{id}/download-tickets
POST /jobs/{job_id}/cancel
POST /jobs/{job_id}/retry
POST /notification-logs/{notification_id}/retry
POST /privacy-requests
POST /privacy-requests/{request_id}/approve
POST /privacy-requests/{request_id}/download-tickets
POST /privacy-requests/{request_id}/reject
PUT /file-uploads/{token}
```

The transitive schema closure missing from the handwritten document is:

```text
AnnouncementOrganizationView
AnnouncementView
AuditLogView
CompleteFileRequest
ContactImportFileColumns
ContactsExportFilters
ContactsExportRequest
CreateAnnouncementRequest
CreateDictionaryValueRequest
CreateFileImportRequest
CreatePrivacyRequest
DictionaryValueView
DownloadTicketView
ExportView
FileReferenceView
FileView
HealthStatus
ImportErrorsExportRequest
ImportErrorsFilters
ImportMapping
ListEnvelope_AnnouncementOrganizationView_
ListEnvelope_AnnouncementView_
ListEnvelope_AuditLogView_
ListEnvelope_DictionaryValueView_
ListEnvelope_FileView_
ListEnvelope_JobView_
ListEnvelope_PlatformJobView_
ListEnvelope_PrivacyRequestView_
PatchAnnouncementRequest
PatchDictionaryValueRequest
PlatformJobResourceView
PlatformJobView
PrivacyApprovalView
PrivacyEraseView
PrivacyExportView
PrivacyRequestView
RejectPrivacyRequest
SingleEnvelope_AnnouncementView_
SingleEnvelope_ContactImportFileColumns_
SingleEnvelope_DictionaryValueView_
SingleEnvelope_DownloadTicketView_
SingleEnvelope_ExportView_
SingleEnvelope_FileView_
SingleEnvelope_PlatformJobView_
SingleEnvelope_PrivacyApprovalView_
SingleEnvelope_PrivacyEraseView_
SingleEnvelope_PrivacyExportView_
SingleEnvelope_PrivacyRequestView_
SingleEnvelope_UploadIntentView_
UploadIntentRequest
UploadIntentView
VersionInfo
```

## File Structure

- Create `scripts/openapi_contract.py` — pure comparison, normalization, schema closure and synchronization functions.
- Create `scripts/check_openapi_coverage.py` — read-only CLI gate with deterministic diagnostics.
- Create `scripts/sync_openapi_doc_coverage.py` — one-way development helper that inserts missing runtime operations and their schema closure into the handwritten document.
- Create `scripts/tests/test_openapi_contract.py` — unit tests for normalization, comparison, schema closure, synchronization and reference validation.
- Create `scripts/tests/test_openapi_contract_snapshot.py` — repository-level auth, success-DTO and sensitive-field locks for all 42 newly covered operations.
- Modify `docs/api/OPENAPI-31.json` — add implemented operation coverage and update stale scope metadata.
- Modify `Makefile` — expose and run `check-contract-coverage` in `check-fast`.
- Modify `.github/workflows/ci-fast.yml` — run the coverage gate for every fast-CI invocation.
- Modify `.github/workflows/ci-full.yml` — run the coverage gate before generation on main and premerge checks.
- Modify `scripts/README.md` — document the checker, sync helper and anti-drift workflow.
- Modify `docs/quality/CI-AND-ACCEPTANCE.md` — document the unconditional contract-coverage gate.
- Create `docs/delivery/AUD04-OPENAPI-COVERAGE.md` — delivery evidence and residual review status.
- Modify `docs/delivery/TASKS.md` — mark AUD-04 implementation done/connected while keeping independent review separate.
- Modify `docs/delivery/IMPACT-REGISTER.md` — record contract/document tooling impact.
- Modify `docs/WORK-LOG.md` — record commands, results and unverified items.

---

### Task 1: Build the deterministic coverage model

**Files:**
- Create: `scripts/openapi_contract.py`
- Test: `scripts/tests/test_openapi_contract.py`

**Interfaces:**
- Consumes: loaded OpenAPI dictionaries and document server URLs.
- Produces:
  - `HTTP_METHODS: frozenset[str]`
  - `OperationKey(method: str, path: str)`
  - `CoverageReport(missing_operations, document_only_operations)`
  - `load_document(path: Path) -> dict[str, object]`
  - `document_base_path(document: dict[str, object]) -> str`
  - `normalize_path(path: str, base_path: str = "") -> str`
  - `operation_inventory(document: dict[str, object]) -> dict[OperationKey, tuple[str, dict[str, object]]]`
  - `compare_operations(runtime: dict[str, object], document: dict[str, object]) -> CoverageReport`
  - `dangling_internal_refs(document: dict[str, object]) -> frozenset[str]`

- [x] **Step 1: Write the failing normalization and comparison tests**

Create `scripts/tests/test_openapi_contract.py`:

```python
import json
import tempfile
import unittest
from pathlib import Path

from scripts.openapi_contract import (
    OperationKey,
    compare_operations,
    dangling_internal_refs,
    document_base_path,
    load_document,
    normalize_path,
    operation_inventory,
)


def _document(paths=None, schemas=None, server=None):
    return {
        "openapi": "3.1.0",
        "info": {"title": "fixture", "version": "1"},
        "servers": (
            [{"url": server}]
            if server is not None
            else [{"url": "https://example.invalid/api/v1"}]
        ),
        "paths": paths or {},
        "components": {"schemas": schemas or {}},
    }


class OpenAPIContractTests(unittest.TestCase):
    def test_load_document_reads_utf8_json(self):
        payload = _document(paths={"/health": {"get": {"responses": {}}}})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "openapi.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertEqual(load_document(path), payload)

    def test_document_base_path_uses_server_path(self):
        self.assertEqual(
            document_base_path(
                _document(server="https://example.invalid/api/v1")
            ),
            "/api/v1",
        )
        self.assertEqual(document_base_path(_document(server=None)), "/api/v1")
        self.assertEqual(document_base_path({"servers": []}), "")

    def test_normalizes_server_prefix_and_parameter_names(self):
        self.assertEqual(
            normalize_path("/api/v1/announcements/{announcement_id}", "/api/v1"),
            "/announcements/{}",
        )
        self.assertEqual(
            normalize_path("/announcements/{id}", "/api/v1"),
            "/announcements/{}",
        )
        self.assertEqual(normalize_path("/health", "/api/v1"), "/health")

    def test_inventory_ignores_non_operation_keys(self):
        document = _document(
            paths={
                "/items/{id}": {
                    "parameters": [{"name": "id", "in": "path"}],
                    "get": {"operationId": "read"},
                    "x-owner": "team",
                }
            }
        )
        inventory = operation_inventory(document)
        self.assertEqual(
            set(inventory),
            {OperationKey("GET", "/items/{}")},
        )

    def test_inventory_rejects_duplicate_normalized_operations(self):
        document = _document(
            paths={
                "/items/{id}": {"get": {"operationId": "one"}},
                "/items/{item_id}": {"get": {"operationId": "two"}},
            }
        )
        with self.assertRaisesRegex(ValueError, "duplicate normalized operation"):
            operation_inventory(document)

    def test_compare_reports_missing_and_document_only_operations(self):
        runtime = _document(
            server=None,
            paths={
                "/api/v1/jobs/{job_id}": {"get": {"operationId": "jobs.get"}},
                "/api/v1/files/{file_id}": {"get": {"operationId": "files.get"}},
            },
        )
        handwritten = _document(
            paths={
                "/jobs/{id}": {"get": {"operationId": "jobs.get"}},
                "/planned": {"post": {"operationId": "planned.post"}},
            }
        )
        report = compare_operations(runtime, handwritten)
        self.assertEqual(
            report.missing_operations,
            frozenset({OperationKey("GET", "/files/{}")}),
        )
        self.assertEqual(
            report.document_only_operations,
            frozenset({OperationKey("POST", "/planned")}),
        )
        self.assertFalse(report.is_clean)

    def test_clean_report_accepts_parameter_name_differences(self):
        runtime = _document(
            server=None,
            paths={"/api/v1/jobs/{job_id}": {"get": {"operationId": "get"}}},
        )
        handwritten = _document(
            paths={"/jobs/{id}": {"get": {"operationId": "get"}}}
        )
        self.assertTrue(compare_operations(runtime, handwritten).is_clean)

    def test_dangling_internal_refs_reports_missing_pointer(self):
        document = _document(
            paths={
                "/items": {
                    "get": {
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "$ref": "#/components/schemas/Missing"
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            schemas={"Existing": {"type": "object"}},
        )
        self.assertEqual(
            dangling_internal_refs(document),
            frozenset({"#/components/schemas/Missing"}),
        )

    def test_dangling_internal_refs_escapes_json_pointer_tokens(self):
        document = _document(
            schemas={
                "A/B~C": {"type": "object"},
                "Holder": {"$ref": "#/components/schemas/A~1B~0C"},
            }
        )
        self.assertEqual(dangling_internal_refs(document), frozenset())
```

- [x] **Step 2: Run the tests to verify they fail**

Run:

```bash
python3 -m unittest scripts.tests.test_openapi_contract -v
```

Expected: import failure because `scripts.openapi_contract` does not exist.

- [x] **Step 3: Implement the coverage model**

Create `scripts/openapi_contract.py`:

```python
"""Compare implemented OpenAPI operations with the handwritten contract."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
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
    for server in document.get("servers", []):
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
        if not isinstance(path_item, dict):
            raise ValueError(f"path item {path} must be an object")
        for raw_method, operation in path_item.items():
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
```

- [x] **Step 4: Run the focused tests**

Run:

```bash
python3 -m unittest scripts.tests.test_openapi_contract -v
```

Expected: 9 tests pass.

- [x] **Step 5: Commit Task 1**

```bash
git add scripts/openapi_contract.py scripts/tests/test_openapi_contract.py
git commit -m "test(aud04): define openapi coverage model"
```

---

### Task 2: Add schema closure and executable check/sync tools

**Files:**
- Modify: `scripts/openapi_contract.py`
- Create: `scripts/check_openapi_coverage.py`
- Create: `scripts/sync_openapi_doc_coverage.py`
- Modify: `scripts/tests/test_openapi_contract.py`

**Interfaces:**
- Consumes: Task 1 coverage inventory.
- Produces:
  - `relative_path(path: str, base_path: str) -> str`
  - `missing_schema_closure(runtime, document) -> frozenset[str]`
  - `synchronized_document(runtime, document) -> dict[str, Any]`
  - `scripts.check_openapi_coverage.main(argv: list[str] | None = None) -> int`
  - `scripts.sync_openapi_doc_coverage.main(argv: list[str] | None = None) -> int`

- [x] **Step 1: Add failing schema and synchronization tests**

Extend the import block at the top of
`scripts/tests/test_openapi_contract.py`:

```python
from scripts.openapi_contract import (
    missing_schema_closure,
    relative_path,
    synchronized_document,
)
```

Then add these methods inside the existing `OpenAPIContractTests` class, at the
same indentation as the Task 1 test methods:

```python
    def test_relative_path_removes_only_the_server_base(self):
        self.assertEqual(
            relative_path("/api/v1/files/{file_id}", "/api/v1"),
            "/files/{file_id}",
        )
        self.assertEqual(relative_path("/health", "/api/v1"), "/health")

    def test_schema_closure_walks_nested_refs(self):
        runtime = _document(
            server=None,
            paths={
                "/api/v1/files/{file_id}": {
                    "get": {
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "$ref": (
                                                "#/components/schemas/"
                                                "SingleEnvelope_FileView_"
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            schemas={
                "SingleEnvelope_FileView_": {
                    "type": "object",
                    "properties": {
                        "data": {"$ref": "#/components/schemas/FileView"}
                    },
                },
                "FileView": {
                    "type": "object",
                    "properties": {
                        "reference": {
                            "$ref": "#/components/schemas/FileReferenceView"
                        }
                    },
                },
                "FileReferenceView": {"type": "object"},
            },
        )
        handwritten = _document(paths={}, schemas={})
        self.assertEqual(
            missing_schema_closure(runtime, handwritten),
            frozenset(
                {
                    "SingleEnvelope_FileView_",
                    "FileView",
                    "FileReferenceView",
                }
            ),
        )

    def test_sync_adds_missing_operation_and_closure_only(self):
        runtime = _document(
            server=None,
            paths={
                "/api/v1/files/{file_id}": {
                    "get": {
                        "operationId": "files.get",
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "$ref": (
                                                "#/components/schemas/"
                                                "SingleEnvelope_FileView_"
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            schemas={
                "SingleEnvelope_FileView_": {
                    "type": "object",
                    "properties": {
                        "data": {"$ref": "#/components/schemas/FileView"}
                    },
                },
                "FileView": {"type": "object"},
            },
        )
        handwritten = _document(
            paths={"/jobs/{id}": {"get": {"operationId": "handwritten.jobs"}}},
            schemas={"Handwritten": {"type": "object"}},
        )
        synchronized = synchronized_document(runtime, handwritten)
        self.assertEqual(
            synchronized["paths"]["/files/{file_id}"]["get"]["operationId"],
            "files.get",
        )
        self.assertEqual(
            synchronized["paths"]["/jobs/{id}"]["get"]["operationId"],
            "handwritten.jobs",
        )
        self.assertIn("FileView", synchronized["components"]["schemas"])
        self.assertIn("Handwritten", synchronized["components"]["schemas"])
        self.assertEqual(handwritten["paths"].keys(), {"/jobs/{id}"})

    def test_sync_does_not_overwrite_existing_operation(self):
        runtime = _document(
            server=None,
            paths={"/api/v1/jobs": {"get": {"description": "runtime"}}},
        )
        handwritten = _document(
            paths={
                "/jobs": {
                    "get": {"description": "reviewed document wording"}
                }
            }
        )
        synchronized = synchronized_document(runtime, handwritten)
        self.assertEqual(
            synchronized["paths"]["/jobs"]["get"]["description"],
            "reviewed document wording",
        )

    def test_sync_is_idempotent(self):
        runtime = _document(
            server=None,
            paths={"/health": {"get": {"responses": {"200": {}}}}},
            schemas={"HealthStatus": {"type": "object"}},
        )
        handwritten = _document(paths={}, schemas={})
        once = synchronized_document(runtime, handwritten)
        twice = synchronized_document(runtime, once)
        self.assertEqual(once, twice)
```

- [x] **Step 2: Run the tests to verify they fail**

Run:

```bash
python3 -m unittest scripts.tests.test_openapi_contract -v
```

Expected: import failure for `missing_schema_closure`, `relative_path` or `synchronized_document`.

- [x] **Step 3: Implement schema closure and synchronization**

Append to `scripts/openapi_contract.py`:

```python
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
            yield ref[len(prefix) :]


def missing_schema_closure(
    runtime: dict[str, Any],
    document: dict[str, Any],
) -> frozenset[str]:
    runtime_operations = operation_inventory(runtime)
    document_operations = set(operation_inventory(document))
    runtime_schemas = runtime.get("components", {}).get("schemas", {})
    document_schemas = document.get("components", {}).get("schemas", {})
    if not isinstance(runtime_schemas, dict):
        raise ValueError("runtime components.schemas must be an object")
    if not isinstance(document_schemas, dict):
        raise ValueError("document components.schemas must be an object")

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
    synchronized = json.loads(json.dumps(document))
    runtime_base = document_base_path(runtime)
    runtime_operations = operation_inventory(runtime)
    document_keys = set(operation_inventory(document))
    paths = synchronized.setdefault("paths", {})
    if not isinstance(paths, dict):
        raise ValueError("document paths must be an object")

    for key in sorted(runtime_operations.keys() - document_keys):
        runtime_path, operation = runtime_operations[key]
        document_path = relative_path(runtime_path, runtime_base)
        path_item = paths.setdefault(document_path, {})
        if not isinstance(path_item, dict):
            raise ValueError(f"document path item {document_path} must be an object")
        path_item[key.method.lower()] = json.loads(json.dumps(operation))

    schemas = (
        synchronized.setdefault("components", {})
        .setdefault("schemas", {})
    )
    if not isinstance(schemas, dict):
        raise ValueError("document components.schemas must be an object")
    runtime_schemas = runtime.get("components", {}).get("schemas", {})
    for name in sorted(missing_schema_closure(runtime, document)):
        schemas[name] = json.loads(json.dumps(runtime_schemas[name]))
    return synchronized
```

- [x] **Step 4: Create the read-only checker**

Create `scripts/check_openapi_coverage.py`:

```python
"""Fail when handwritten OpenAPI coverage differs from the runtime lock."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.openapi_contract import (  # noqa: E402
    compare_operations,
    dangling_internal_refs,
    load_document,
    missing_schema_closure,
)

DEFAULT_RUNTIME = ROOT / "Service/contracts/openapi.lock.json"
DEFAULT_DOCUMENT = ROOT / "docs/api/OPENAPI-31.json"


def _print_operations(label: str, operations) -> None:
    for operation in sorted(operations):
        print(f"{label}: {operation.method} {operation.path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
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

    operation_count = len(
        {
            (method, path)
            for path, item in document["paths"].items()
            for method in item
            if method.lower()
            in {"get", "put", "post", "delete", "patch", "head", "options", "trace"}
        }
    )
    schema_count = len(document.get("components", {}).get("schemas", {}))
    print(
        f"openapi coverage ok: {operation_count} operations, "
        f"{schema_count} schemas"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [x] **Step 5: Create the synchronization helper**

Create `scripts/sync_openapi_doc_coverage.py`:

```python
"""Synchronize missing implemented operations into handwritten OpenAPI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.openapi_contract import (  # noqa: E402
    load_document,
    synchronized_document,
)

DEFAULT_RUNTIME = ROOT / "Service/contracts/openapi.lock.json"
DEFAULT_DOCUMENT = ROOT / "docs/api/OPENAPI-31.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--document", type=Path, default=DEFAULT_DOCUMENT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    runtime = load_document(args.runtime)
    document = load_document(args.document)
    synchronized = synchronized_document(runtime, document)
    output = (
        json.dumps(synchronized, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    current = args.document.read_bytes()

    if args.check:
        return 0 if current == output else 1
    if current == output:
        print(f"unchanged {args.document}")
        return 0
    args.document.write_bytes(output)
    print(f"wrote {args.document}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [x] **Step 6: Run the tests**

Run:

```bash
python3 -m unittest scripts.tests.test_openapi_contract -v
python3 scripts/check_openapi_coverage.py
```

Expected:

- 14 unit tests pass.
- Checker exits 1 and reports exactly 42 missing operations and 52 missing schemas.

- [x] **Step 7: Commit Task 2**

```bash
git add \
  scripts/openapi_contract.py \
  scripts/check_openapi_coverage.py \
  scripts/sync_openapi_doc_coverage.py \
  scripts/tests/test_openapi_contract.py
git commit -m "feat(aud04): add openapi coverage check and sync tools"
```

---

### Task 3: Add the missing implemented operations and schema closure

**Files:**
- Modify: `docs/api/OPENAPI-31.json`

**Interfaces:**
- Consumes: Task 2 synchronization helper and current runtime lock.
- Produces: a handwritten document whose operation and schema inventory matches the implemented runtime surface.

- [x] **Step 1: Capture the expected RED state**

Run:

```bash
python3 scripts/check_openapi_coverage.py > /tmp/aud04-before.txt; test $? -eq 1
```

Expected: command succeeds because the checker exits 1. Inspect:

```bash
rg -c '^missing runtime operation:' /tmp/aud04-before.txt
rg -c '^missing schema:' /tmp/aud04-before.txt
```

Expected counts: `42` and `52`.

- [x] **Step 2: Apply the deterministic coverage synchronization**

Run:

```bash
python3 scripts/sync_openapi_doc_coverage.py
```

Expected:

```text
wrote /home/biaogeai002/desktop/worker-space/whatsapp/.worktrees/aud04-openapi-coverage-plan/docs/api/OPENAPI-31.json
```

- [x] **Step 3: Replace stale scope metadata**

In `docs/api/OPENAPI-31.json`, replace the current `info.title` and
`info.description` values with:

```json
"title": "WhatsApp Platform API - implemented contract coverage",
"description": "由 DOC04 契约与当前运行时 OpenAPI 对齐的可审查工件。文档 server 的 /api/v1 前缀适用业务 API；/health 与 /version 为根路径。现有手写说明继续保留；为实现覆盖补齐的 operation 与 schema 来自对应版本的 Service/contracts/openapi.lock.json，并通过 scripts/check_openapi_coverage.py 检查 operation、schema closure 和内部 $ref。该文件不新增产品能力；已实现子集、权限、错误码和验收仍以 API-CONTRACT、路由测试及交付证据为准。"
```

Do not retain the stale sentence `端点总数：104 路径。`; the executable gate is the source of truth.

- [x] **Step 4: Verify every expected operation and schema exists**

Run:

```bash
python3 scripts/check_openapi_coverage.py
python3 -m json.tool docs/api/OPENAPI-31.json >/dev/null
python3 scripts/sync_openapi_doc_coverage.py --check
```

Expected:

```text
openapi coverage ok: 175 operations, 249 schemas
```

Both JSON and sync-check commands exit 0.

- [x] **Step 5: Inspect the diff for accidental semantic replacement**

Run:

```bash
git diff --stat -- docs/api/OPENAPI-31.json
git diff -- docs/api/OPENAPI-31.json | rg '^[-+]\s+"/(auth|tenants|organizations|members|roles|connections|conversations)' || true
```

Expected: additions are concentrated under announcements, audit logs,
contact imports, dictionaries, exports, files, jobs, notification logs,
platform jobs, privacy requests, health and version. Existing reviewed
`/auth`, `/tenants`, `/organizations`, `/members`, `/roles`, `/connections`
and `/conversations` operation descriptions are not rewritten.

- [x] **Step 6: Commit Task 3**

```bash
git add docs/api/OPENAPI-31.json
git commit -m "docs(aud04): cover implemented operations in openapi"
```

---

### Task 4: Lock authentication, success DTOs and sensitive-field boundaries

**Files:**
- Create: `scripts/tests/test_openapi_contract_snapshot.py`
- Modify: `Service/tests/integration/developer/test_f0803a_contract.py`

**Interfaces:**
- Consumes: final `docs/api/OPENAPI-31.json` and repository root paths.
- Produces: repository-level assertions for all 42 newly covered operations.

- [x] **Step 1: Write the failing repository snapshot tests**

Create `scripts/tests/test_openapi_contract_snapshot.py`:

```python
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT_PATH = ROOT / "docs/api/OPENAPI-31.json"

PUBLIC_OPERATIONS = {
    ("GET", "/health"),
    ("GET", "/version"),
}

P_ONLY_OPERATIONS = {
    ("GET", "/platform-jobs"),
    ("GET", "/platform-jobs/{}"),
}

M_ONLY_OPERATIONS = {
    ("DELETE", "/announcements/{}"),
    ("DELETE", "/files/{}"),
    ("GET", "/announcements"),
    ("GET", "/announcements/organizations"),
    ("GET", "/announcements/{}"),
    ("GET", "/audit-logs"),
    ("GET", "/contact-imports/files/{}/columns"),
    ("GET", "/dictionaries"),
    ("GET", "/dictionaries/{}"),
    ("GET", "/exports/{}"),
    ("GET", "/file-downloads/{}"),
    ("GET", "/files"),
    ("GET", "/files/{}"),
    ("GET", "/jobs"),
    ("GET", "/notification-logs/{}"),
    ("GET", "/privacy-requests"),
    ("GET", "/privacy-requests/{}"),
    ("GET", "/privacy-requests/{}/erase"),
    ("GET", "/privacy-requests/{}/export"),
    ("HEAD", "/file-downloads/{}"),
    ("PATCH", "/announcements/{}"),
    ("PATCH", "/dictionaries/{}"),
    ("POST", "/announcements"),
    ("POST", "/contact-imports"),
    ("POST", "/dictionaries"),
    ("POST", "/exports"),
    ("POST", "/exports/{}/download-tickets"),
    ("POST", "/files/upload-intents"),
    ("POST", "/files/{}/complete"),
    ("POST", "/files/{}/download-tickets"),
    ("POST", "/jobs/{}/cancel"),
    ("POST", "/jobs/{}/retry"),
    ("POST", "/notification-logs/{}/retry"),
    ("POST", "/privacy-requests"),
    ("POST", "/privacy-requests/{}/approve"),
    ("POST", "/privacy-requests/{}/download-tickets"),
    ("POST", "/privacy-requests/{}/reject"),
    ("PUT", "/file-uploads/{}"),
}

EXPECTED_SUCCESS_RESPONSES = {
    ("DELETE", "/announcements/{}"): ("204", None),
    ("GET", "/announcements"): ("200", "ListEnvelope_AnnouncementView_"),
    ("GET", "/announcements/organizations"): (
        "200",
        "ListEnvelope_AnnouncementOrganizationView_",
    ),
    ("GET", "/announcements/{}"): ("200", "SingleEnvelope_AnnouncementView_"),
    ("POST", "/announcements"): ("201", "SingleEnvelope_AnnouncementView_"),
    ("PATCH", "/announcements/{}"): ("200", "SingleEnvelope_AnnouncementView_"),
    ("GET", "/audit-logs"): ("200", "ListEnvelope_AuditLogView_"),
    ("GET", "/contact-imports/files/{}/columns"): (
        "200",
        "SingleEnvelope_ContactImportFileColumns_",
    ),
    ("POST", "/contact-imports"): ("202", "SingleEnvelope_JobView_"),
    ("GET", "/dictionaries"): ("200", "ListEnvelope_DictionaryValueView_"),
    ("GET", "/dictionaries/{}"): ("200", "SingleEnvelope_DictionaryValueView_"),
    ("POST", "/dictionaries"): ("201", "SingleEnvelope_DictionaryValueView_"),
    ("PATCH", "/dictionaries/{}"): (
        "200",
        "SingleEnvelope_DictionaryValueView_",
    ),
    ("GET", "/exports/{}"): ("200", "SingleEnvelope_ExportView_"),
    ("POST", "/exports"): ("202", "SingleEnvelope_JobView_"),
    ("POST", "/exports/{}/download-tickets"): (
        "200",
        "SingleEnvelope_DownloadTicketView_",
    ),
    ("GET", "/file-downloads/{}"): ("200", None),
    ("GET", "/files"): ("200", "ListEnvelope_FileView_"),
    ("GET", "/files/{}"): ("200", "SingleEnvelope_FileView_"),
    ("HEAD", "/file-downloads/{}"): ("200", None),
    ("POST", "/files/upload-intents"): ("201", "SingleEnvelope_UploadIntentView_"),
    ("POST", "/files/{}/complete"): ("202", "SingleEnvelope_JobView_"),
    ("POST", "/files/{}/download-tickets"): (
        "200",
        "SingleEnvelope_DownloadTicketView_",
    ),
    ("DELETE", "/files/{}"): ("202", "SingleEnvelope_JobView_"),
    ("GET", "/jobs"): ("200", "ListEnvelope_JobView_"),
    ("POST", "/jobs/{}/cancel"): ("202", "SingleEnvelope_JobView_"),
    ("POST", "/jobs/{}/retry"): ("202", "SingleEnvelope_JobView_"),
    ("GET", "/notification-logs/{}"): (
        "200",
        "SingleEnvelope_NotificationLogView_",
    ),
    ("POST", "/notification-logs/{}/retry"): (
        "202",
        "SingleEnvelope_NotificationLogView_",
    ),
    ("GET", "/platform-jobs"): ("200", "ListEnvelope_PlatformJobView_"),
    ("GET", "/platform-jobs/{}"): ("200", "SingleEnvelope_PlatformJobView_"),
    ("GET", "/privacy-requests"): ("200", "ListEnvelope_PrivacyRequestView_"),
    ("GET", "/privacy-requests/{}"): (
        "200",
        "SingleEnvelope_PrivacyRequestView_",
    ),
    ("POST", "/privacy-requests"): ("201", "SingleEnvelope_PrivacyRequestView_"),
    ("POST", "/privacy-requests/{}/approve"): (
        "202",
        "SingleEnvelope_PrivacyApprovalView_",
    ),
    ("POST", "/privacy-requests/{}/reject"): (
        "200",
        "SingleEnvelope_PrivacyRequestView_",
    ),
    ("GET", "/privacy-requests/{}/export"): (
        "200",
        "SingleEnvelope_PrivacyExportView_",
    ),
    ("GET", "/privacy-requests/{}/erase"): (
        "200",
        "SingleEnvelope_PrivacyEraseView_",
    ),
    ("POST", "/privacy-requests/{}/download-tickets"): (
        "200",
        "SingleEnvelope_DownloadTicketView_",
    ),
    ("PUT", "/file-uploads/{}"): ("204", None),
    ("GET", "/health"): ("200", "HealthStatus"),
    ("GET", "/version"): ("200", "VersionInfo"),
}

EXPECTED_REQUEST_SCHEMAS = {
    ("PATCH", "/announcements/{}"): {"PatchAnnouncementRequest"},
    ("PATCH", "/dictionaries/{}"): {"PatchDictionaryValueRequest"},
    ("POST", "/announcements"): {"CreateAnnouncementRequest"},
    ("POST", "/contact-imports"): {"CreateFileImportRequest"},
    ("POST", "/dictionaries"): {"CreateDictionaryValueRequest"},
    ("POST", "/exports"): {
        "ContactsExportRequest",
        "ImportErrorsExportRequest",
    },
    ("POST", "/files/upload-intents"): {"UploadIntentRequest"},
    ("POST", "/files/{}/complete"): {"CompleteFileRequest"},
    ("POST", "/privacy-requests"): {"CreatePrivacyRequest"},
    ("POST", "/privacy-requests/{}/reject"): {"RejectPrivacyRequest"},
}


def _document():
    return json.loads(DOCUMENT_PATH.read_text(encoding="utf-8"))


def _operations(document):
    result = {}
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if method.lower() in {
                "get",
                "put",
                "post",
                "delete",
                "patch",
                "head",
                "options",
                "trace",
            }:
                result[(method.upper(), path)] = operation
    return result


def _success_ref(operation, status):
    response = operation["responses"][status]
    content = response.get("content")
    if not content:
        return None
    schema = content["application/json"]["schema"]
    ref = schema.get("$ref")
    return ref.rsplit("/", 1)[-1] if isinstance(ref, str) else None


def _schema_refs(value):
    refs = set()
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            refs.add(ref.rsplit("/", 1)[-1])
        for child in value.values():
            refs.update(_schema_refs(child))
    elif isinstance(value, list):
        for child in value:
            refs.update(_schema_refs(child))
    return refs


class OpenAPIContractSnapshotTests(unittest.TestCase):
    def test_newly_covered_auth_groups_are_exact(self):
        operations = _operations(_document())
        self.assertEqual(
            {
                key
                for key in PUBLIC_OPERATIONS
                if "security" in operations[key]
            },
            set(),
        )
        self.assertEqual(
            {
                key
                for key in M_ONLY_OPERATIONS
                if operations[key].get("security") != [{"M": []}]
            },
            set(),
        )
        self.assertEqual(
            {
                key
                for key in P_ONLY_OPERATIONS
                if operations[key].get("security") != [{"P": []}]
            },
            set(),
        )

    def test_success_responses_are_exact(self):
        operations = _operations(_document())
        mismatches = {}
        for key, (status, expected_ref) in EXPECTED_SUCCESS_RESPONSES.items():
            self.assertIn(status, operations[key]["responses"])
            actual = _success_ref(operations[key], status)
            if actual != expected_ref:
                mismatches[key] = (expected_ref, actual)
        self.assertEqual(mismatches, {})

    def test_request_schemas_are_exact(self):
        operations = _operations(_document())
        actual = {
            key: _schema_refs(operation.get("requestBody", {}))
            for key, operation in operations.items()
            if (
                key
                in (
                    PUBLIC_OPERATIONS
                    | P_ONLY_OPERATIONS
                    | M_ONLY_OPERATIONS
                )
                and "requestBody" in operation
            )
        }
        self.assertEqual(actual, EXPECTED_REQUEST_SCHEMAS)

    def test_error_responses_use_the_shared_error_schema(self):
        operations = _operations(_document())
        mismatches = {}
        for key, operation in operations.items():
            if key not in (
                PUBLIC_OPERATIONS | P_ONLY_OPERATIONS | M_ONLY_OPERATIONS
            ):
                continue
            for status, response in operation["responses"].items():
                if not status.startswith(("4", "5")):
                    continue
                refs = _schema_refs(response)
                if "ErrorBody" not in refs:
                    mismatches[(key, status)] = sorted(refs)
        self.assertEqual(mismatches, {})

    def test_public_health_and_version_have_no_security_requirement(self):
        operations = _operations(_document())
        for key in (("GET", "/health"), ("GET", "/version")):
            self.assertNotIn("security", operations[key])

    def test_platform_jobs_are_p_only(self):
        operations = _operations(_document())
        for key in P_ONLY_OPERATIONS:
            self.assertEqual(operations[key]["security"], [{"P": []}])
            self.assertNotIn({"M": []}, operations[key]["security"])

    def test_file_and_export_views_expose_no_storage_secrets(self):
        schemas = _document()["components"]["schemas"]
        forbidden = {
            "storage_key",
            "storage_path",
            "object_url",
            "upload_token",
            "upload_token_hash",
        }
        for schema_name in ("FileView", "ExportView", "FileReferenceView"):
            properties = schemas[schema_name].get("properties", {})
            self.assertEqual(set(properties) & forbidden, set())

    def test_platform_job_view_exposes_no_tenant_or_lease_fields(self):
        properties = _document()["components"]["schemas"][
            "PlatformJobView"
        ].get("properties", {})
        forbidden = {
            "tenant_id",
            "initiator_id",
            "lease_until",
            "lease_generation",
            "payload",
        }
        self.assertEqual(set(properties) & forbidden, set())

    def test_privacy_and_audit_views_expose_no_credentials(self):
        schemas = _document()["components"]["schemas"]
        forbidden = {"password", "token", "secret", "authorization", "cookie"}
        for schema_name in (
            "PrivacyRequestView",
            "PrivacyExportView",
            "PrivacyEraseView",
            "AuditLogView",
        ):
            serialized = json.dumps(schemas[schema_name]).lower()
            for field in forbidden:
                self.assertNotIn(f'"{field}"', serialized)
```

- [x] **Step 2: Run the tests to verify their current disposition**

Run:

```bash
python3 -m unittest scripts.tests.test_openapi_contract_snapshot -v
```

Expected before Task 3: failures from missing paths/schemas.
Expected after Task 3: all 9 tests pass.

- [x] **Step 3: Correct any mismatch without changing runtime behavior**

For each reported mismatch, inspect the corresponding API contract section and
the runtime lock. Update only `docs/api/OPENAPI-31.json`. Never alter a route
or schema in `Service/app` to make this document test pass.

In `Service/tests/integration/developer/test_f0803a_contract.py`, add
`import json` and parse the downloaded artifact after the byte-equality
assertion:

```python
    document = json.loads(response.content)
    assert document["openapi"] == "3.1.0"
    assert document["paths"]
```

This keeps the existing `private, no-store`, permission, checksum and exact
file-byte checks while proving the downloaded artifact remains parseable JSON.

- [x] **Step 4: Re-run both contract suites**

Run:

```bash
python3 -m unittest \
  scripts.tests.test_openapi_contract \
  scripts.tests.test_openapi_contract_snapshot \
  -v
python3 scripts/check_openapi_coverage.py
```

Expected: 23 tests pass and coverage reports 175 operations / 249 schemas.

- [x] **Step 5: Commit Task 4**

```bash
git add \
  scripts/tests/test_openapi_contract_snapshot.py \
  Service/tests/integration/developer/test_f0803a_contract.py \
  docs/api/OPENAPI-31.json
git commit -m "test(aud04): lock implemented openapi contract surface"
```

---

### Task 5: Enforce coverage in local and GitHub gates

**Files:**
- Modify: `Makefile`
- Modify: `.github/workflows/ci-fast.yml`
- Modify: `.github/workflows/ci-full.yml`
- Modify: `scripts/README.md`
- Modify: `docs/quality/CI-AND-ACCEPTANCE.md`

**Interfaces:**
- Consumes: Task 2 checker.
- Produces: unconditional local and remote coverage enforcement.

- [x] **Step 1: Add the Make targets**

In `Makefile`, add `check-contract-coverage` to `.PHONY`, add this target before
`check-fast`, and run it first in `check-fast`:

```make
.PHONY: up down t03-up t03-down acceptance-up acceptance-down acceptance-status acceptance-health acceptance-browser-up acceptance-browser-down export-contract check-contract-coverage dev-backend dev-admin check check-fast check-db ci-status
```

```make
check-contract-coverage: ## 校验手写 OpenAPI 覆盖所有已实现 operation 与 schema 闭包
	python3 scripts/check_openapi_coverage.py
```

```make
check-fast: ## 切片快速门禁：工具测试、无库后端单测和前端静态/单测
	$(MAKE) check-contract-coverage
	python3 -m unittest discover -s scripts/tests -p 'test_*.py'
	cd Service && uv run pytest -q --no-cov tests/unit
	cd Service && uv run ruff check app tests scripts
	cd Service && uv run mypy app
	pnpm -r run lint
	pnpm -r run typecheck
	pnpm -r test
```

- [x] **Step 2: Enforce coverage in fast CI**

In `.github/workflows/ci-fast.yml`, inside the `plan` job's
`select impacted suites` step, insert before `python3 scripts/test_impact.py`:

```yaml
          python3 scripts/check_openapi_coverage.py
```

Keep the existing `git diff --check` and impact selector unchanged.

- [x] **Step 3: Enforce coverage in full CI**

In `.github/workflows/ci-full.yml`, add a step immediately after checkout in
the `frontend` job:

```yaml
      - name: verify handwritten OpenAPI coverage
        run: python3 scripts/check_openapi_coverage.py
```

- [x] **Step 4: Document the scripts**

Add these rows to the file table in `scripts/README.md`:

```markdown
| `openapi_contract.py` | 规范化运行时与手写 OpenAPI 的 path/method/schema 集合，计算缺失 operation、文档多余 operation、schema 闭包和悬空内部 `$ref` |
| `check_openapi_coverage.py` | 只读门禁：要求手写文档覆盖全部已实现 operation 及依赖 schema；发现漂移时退出 1 |
| `sync_openapi_doc_coverage.py` | 开发辅助：只补齐手写文档缺失的运行时 operation/schema，不覆盖已有手写内容；`--check` 只检查是否已同步 |
```

Add this workflow section:

````markdown
## OpenAPI 覆盖维护

运行时锁工件由 `Service/scripts/export_openapi.py` 生成，手写文档必须覆盖同一
operation/schema 集合。契约变更后先导出锁工件，再运行：

```bash
python3 scripts/check_openapi_coverage.py
python3 scripts/sync_openapi_doc_coverage.py
python3 scripts/check_openapi_coverage.py
```

`sync_openapi_doc_coverage.py` 只补缺失项，不重写已有手写 operation。任何由它
补入的内容仍需按 API-CONTRACT 核对身份、权限、错误码和 DTO；同步器不是审核器。
````

- [x] **Step 5: Document CI behavior**

Append to `docs/quality/CI-AND-ACCEPTANCE.md`:

```markdown
### 手写 OpenAPI 覆盖门禁

`ci-fast` 和 `ci-full` 都执行
`python3 scripts/check_openapi_coverage.py`。门禁把 `/api/v1` server 前缀和
path 参数名规范化后，同时要求：

- 每个运行时 operation 都存在于 `docs/api/OPENAPI-31.json`；
- 手写文档不声明运行时已不存在的 operation；
- 每个新增 operation 引用的 schema 依赖闭包完整；
- 所有内部 `$ref` 可解析。

覆盖通过不代表权限和 DTO 语义已被独立审核；后者仍由
`scripts/tests/test_openapi_contract_snapshot.py`、API 路由测试和 REV-003 负责。
```

- [x] **Step 6: Run the local gate**

Run:

```bash
make check-contract-coverage
python3 -m unittest \
  scripts.tests.test_openapi_contract \
  scripts.tests.test_openapi_contract_snapshot \
  -v
git diff --check
```

Expected: coverage succeeds, 23 tests pass and no whitespace errors are reported.

- [x] **Step 7: Commit Task 5**

```bash
git add \
  Makefile \
  .github/workflows/ci-fast.yml \
  .github/workflows/ci-full.yml \
  scripts/README.md \
  docs/quality/CI-AND-ACCEPTANCE.md
git commit -m "ci(aud04): enforce openapi coverage"
```

---

### Task 6: Record delivery evidence and run final gates

**Files:**
- Create: `docs/delivery/AUD04-OPENAPI-COVERAGE.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/delivery/IMPACT-REGISTER.md`
- Modify: `docs/WORK-LOG.md`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces: an independently reviewable delivery record and verified handoff.

- [x] **Step 1: Run the complete focused verification**

Run:

```bash
python3 scripts/check_openapi_coverage.py
python3 scripts/sync_openapi_doc_coverage.py --check
python3 -m unittest \
  scripts.tests.test_openapi_contract \
  scripts.tests.test_openapi_contract_snapshot \
  -v
APP_ENV=test \
  /home/biaogeai002/desktop/worker-space/whatsapp/Service/.venv/bin/python \
  -m pytest -q -p no:cacheprovider --no-cov \
  tests/integration/contracts/test_openapi_lock.py \
  -k 'lock_file_exists or matches_lock or contract_surfaces'
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
python3 -m json.tool docs/api/OPENAPI-31.json >/dev/null
git diff --check
```

Run the pytest command from `Service/`. Expected:

- Coverage: `openapi coverage ok: 175 operations, 249 schemas`.
- Sync check exits 0.
- 23 tooling tests pass.
- 3 focused OpenAPI lock tests pass.
- Generated TypeScript has no diff.
- JSON and whitespace checks pass.

With an isolated MySQL schema, also run from `Service/`:

```bash
APP_ENV=test REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov \
  tests/integration/developer/test_f0803a_contract.py
```

Expected: all 3 developer artifact tests pass, including JSON parsing of the
downloaded OpenAPI artifact.

- [x] **Step 2: Run the project fast gate in a normal socket-enabled environment**

Run from the repository root:

```bash
make check-fast
```

Expected: tooling tests, contract coverage, unit tests, Ruff, mypy, frontend
lint/typecheck/tests all pass. If the current sandbox cannot bind sockets,
re-run outside the sandbox and record that distinction; do not claim a skipped
command passed.

- [x] **Step 3: Create the delivery record**

Create `docs/delivery/AUD04-OPENAPI-COVERAGE.md`:

```markdown
# AUD-04 OpenAPI Coverage

Date: 2026-11-22

Status: connected; independent REV-003 review pending

## Scope

AUD-04 aligns the handwritten OpenAPI document with the currently implemented
runtime lock. It does not add or change product endpoints, permissions, error
codes, schemas or runtime behavior.

## Baseline Debt

- Missing runtime operations before the change: 42.
- Transitively missing schemas before the change: 52.
- Missing operations were limited to F10 contact import/export,
  F20 files/announcements/dictionaries and F21 audit/jobs/notifications/
  platform jobs/privacy, plus root health/version.

## Implemented Coverage

- Runtime and handwritten operation inventories are compared after normalizing
  the `/api/v1` server prefix and path parameter names.
- Document-only operations, missing operations, missing schema dependencies
  and dangling internal `$ref` values fail `check_openapi_coverage.py`.
- `sync_openapi_doc_coverage.py` fills only missing operations and schema
  closure; existing handwritten operation bodies are preserved.
- Final inventory: 175 operations, 249 schemas.

## Security And DTO Audit

`test_openapi_contract_snapshot.py` locks:

- `/health` and `/version` as public operations.
- Both platform-job read routes as P-only.
- The other 38 newly covered operations as M-only.
- Success response DTO references for each newly covered operation.
- Request schema closures for the ten request-bearing operations.
- `ErrorBody` as the only schema on every covered 4xx/5xx response.
- File/export views against storage keys, paths, object URLs and upload tokens.
- Platform Job views against tenant/initiator/lease/payload fields.
- Privacy request/export/erase and audit views against credential fields.

These tests lock the document surface; route-level permission behavior remains
covered by the existing API integration suites.

## Verification

- `python3 scripts/check_openapi_coverage.py`: pass, 175 operations / 249 schemas.
- `python3 scripts/sync_openapi_doc_coverage.py --check`: pass.
- `python3 -m unittest scripts.tests.test_openapi_contract scripts.tests.test_openapi_contract_snapshot -v`: 23 passed.
- Focused OpenAPI lock tests: 3 passed.
- Developer artifact tests with isolated MySQL: 3 passed.
- Generated TypeScript: no diff.
- JSON and `git diff --check`: pass.
- Fast/full CI result: pending until pushed.

## Residual Boundaries

- FastAPI-generated descriptions are not a substitute for API owner review.
- This does not close REV-003 by itself and does not approve any unimplemented
  product contract.
- Full `make check-fast`, GitHub Actions and independent review remain required
  before a merge decision.
```

Replace the verification bullets with the actual command outputs observed in
Steps 1 and 2. Never leave a claimed pass that was not executed.

- [x] **Step 4: Update the implementation ledger**

In `docs/delivery/TASKS.md`, replace the AUD-04 row with:

```markdown
| AUD-04 / P1 | 契约开发：手写 OpenAPI 覆盖、schema 闭包和 `$ref` 门禁 | 规范 server 前缀/参数名后 operation 集合一致；42 个缺口有明确处理；锁/生成类型双跑一致；42 个新增 operation 的 auth/success DTO 被快照测试锁定 | **connected 2026-11-22**；独立 REV-003 审查 pending；见[AUD-04 证据](AUD04-OPENAPI-COVERAGE.md) |
```

The final gate is always the executable 175-operation inventory.

- [x] **Step 5: Add the impact record**

At the end of the latest impact section in `docs/delivery/IMPACT-REGISTER.md`,
add:

```markdown
### IMPACT-AUD04：手写 OpenAPI 覆盖与漂移门禁

- 手写 OpenAPI 增加 42 个已实现 operation 和 52 个依赖 schema，最终为
  175 operations / 249 schemas。
- `/health`、`/version` 保持公开；`/platform-jobs` 保持 P-only；其余新增面
  为 M-only，并由成功 DTO 快照测试锁定。
- 新增标准库 checker/synchronizer 与 `make check-contract-coverage`；fast/full
  CI 防止 operation、schema closure 和内部 `$ref` 再次漂移。
- 不新增或修改产品 endpoint、权限、错误码、运行时 DTO、数据库模型、迁移或
  前端调用行为。
- REV-003 独立审核仍 pending；覆盖门禁通过不能替代语义复查。
```

- [x] **Step 6: Update the work log**

Add a dated `2026-11-22 AUD-04` section to the top of `docs/WORK-LOG.md`:

```markdown
## 2026-11-22 AUD-04 手写 OpenAPI 覆盖

- 基线运行时 175 operations / 249 schemas，手写文档覆盖 133 operations /
  159 schemas，确认 42 个 operation 与 52 个依赖 schema 缺口。
- 新增规范化 coverage checker、missing-only synchronizer、schema 闭包与内部
  `$ref` 校验；快速和全量 CI 均执行该门禁。
- 新增 42 个 operation 的 auth/success DTO/sensitive-field 快照测试，未改变
  产品端点、权限、运行时 DTO 或数据库。
- 实际验证数字以本节的最终命令输出为准；未运行的 CI、真实浏览器或外部依赖
  不标记通过。
```

Append the actual commands and results from Step 1 below that prose.

- [x] **Step 7: Commit Task 6**

```bash
git add \
  docs/delivery/AUD04-OPENAPI-COVERAGE.md \
  docs/delivery/TASKS.md \
  docs/delivery/IMPACT-REGISTER.md \
  docs/WORK-LOG.md
git commit -m "docs(aud04): record openapi coverage delivery"
```

---

## Self-Review

- [x] The plan covers the actual measured debt: 42 operations and 52 schemas.
- [x] Path normalization handles the `/api/v1` server prefix and differing path parameter names.
- [x] Synchronization adds missing operations only and never overwrites reviewed document wording.
- [x] The checker detects missing operations, document-only operations, missing schema closure and dangling `$ref`s.
- [x] Security is independently locked: two public operations, two P-only operations and 38 M-only operations.
- [x] Success DTO references are explicitly asserted for all documented success surfaces.
- [x] Storage, platform-job and credential-sensitive fields have negative assertions.
- [x] Local and GitHub CI executable gates are included.
- [x] No product endpoint, permission, runtime DTO, migration or database change is authorized.
- [x] Independent REV-003 review remains pending after local coverage and CI pass.
- [x] Every code-changing step contains executable code or an exact JSON/YAML/Markdown replacement.
