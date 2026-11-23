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


if __name__ == "__main__":
    unittest.main()
