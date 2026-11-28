import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import check_openapi_coverage, sync_openapi_doc_coverage
from scripts.openapi_contract import (
    OperationKey,
    compare_operations,
    dangling_internal_refs,
    document_base_path,
    load_document,
    missing_schema_closure,
    normalize_path,
    operation_inventory,
    relative_path,
    synchronized_document,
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

    def test_compare_uses_document_base_when_runtime_omits_servers(self):
        runtime = _document(
            paths={"/api/v1/jobs/{job_id}": {"get": {"operationId": "get"}}}
        )
        runtime.pop("servers")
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
                        },
                    }
                },
                "/api/v1/jobs/{job_id}": {
                    "get": {"operationId": "jobs.get"}
                },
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

    def test_sync_rejects_document_only_operation(self):
        runtime = _document(
            server=None,
            paths={"/api/v1/jobs": {"get": {"operationId": "jobs.get"}}},
        )
        handwritten = _document(
            paths={"/planned": {"post": {"operationId": "planned.post"}}}
        )
        with self.assertRaisesRegex(
            ValueError,
            r"document-only operation: POST /planned",
        ):
            synchronized_document(runtime, handwritten)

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


class OpenAPICommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime_path = self.root / "runtime.json"
        self.document_path = self.root / "document.json"

    def tearDown(self):
        self.temp.cleanup()

    def _write(self, path, document):
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def _runtime_with_file_view(self):
        return _document(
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
                "FileView": {"type": "object"},
            },
        )

    def _command_args(self):
        return [
            "--runtime",
            str(self.runtime_path),
            "--document",
            str(self.document_path),
        ]

    def test_checker_reports_missing_operation_and_exits_one(self):
        self._write(self.runtime_path, self._runtime_with_file_view())
        self._write(self.document_path, _document(paths={}, schemas={}))

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = check_openapi_coverage.main(self._command_args())

        self.assertEqual(result, 1)
        self.assertIn(
            "missing runtime operation: GET /files/{}",
            output.getvalue(),
        )

    def test_sync_default_reports_without_writing(self):
        self._write(self.runtime_path, self._runtime_with_file_view())
        self._write(self.document_path, _document(paths={}, schemas={}))
        before = self.document_path.read_bytes()

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = sync_openapi_doc_coverage.main(self._command_args())

        self.assertEqual(result, 0)
        self.assertIn("would write", output.getvalue())
        self.assertEqual(self.document_path.read_bytes(), before)

    def test_sync_check_reports_drift_without_writing(self):
        self._write(self.runtime_path, self._runtime_with_file_view())
        self._write(self.document_path, _document(paths={}, schemas={}))
        before = self.document_path.read_bytes()

        with contextlib.redirect_stdout(io.StringIO()):
            result = sync_openapi_doc_coverage.main(
                [*self._command_args(), "--check"]
            )

        self.assertEqual(result, 1)
        self.assertEqual(self.document_path.read_bytes(), before)

    def _check_equivalent_document(self, *, trailing_newline):
        payload = self._runtime_with_file_view()
        self._write(self.runtime_path, payload)
        canonical = self.runtime_path.read_bytes()
        self.assertTrue(canonical.endswith(b"\n"))
        self.document_path.write_bytes(canonical if trailing_newline else canonical[:-1])
        before = self.document_path.read_bytes()
        self.assertEqual(json.loads(before), json.loads(canonical))
        self.assertEqual(
            set(operation_inventory(payload)), {OperationKey("GET", "/files/{}")}
        )

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = sync_openapi_doc_coverage.main([*self._command_args(), "--check"])

        self.assertEqual(self.document_path.read_bytes(), before)
        self.assertEqual(self.runtime_path.read_bytes(), canonical)
        return result, output.getvalue()

    def test_sync_check_rejects_format_only_drift_without_writing(self):
        result, message = self._check_equivalent_document(trailing_newline=False)
        self.assertEqual(result, 1, message)
        self.assertIn("0 operations, 0 schemas", message)

    def test_sync_check_accepts_canonical_bytes_without_writing(self):
        result, message = self._check_equivalent_document(trailing_newline=True)
        self.assertEqual(result, 0, message)

    def test_sync_write_updates_document_atomically(self):
        self._write(self.runtime_path, self._runtime_with_file_view())
        self._write(self.document_path, _document(paths={}, schemas={}))

        with mock.patch.object(
            sync_openapi_doc_coverage.os,
            "replace",
            wraps=os.replace,
        ) as replace:
            with contextlib.redirect_stdout(io.StringIO()):
                result = sync_openapi_doc_coverage.main(
                    [*self._command_args(), "--write"]
                )

        self.assertEqual(result, 0)
        replace.assert_called_once()
        synchronized = load_document(self.document_path)
        self.assertIn("/files/{file_id}", synchronized["paths"])
        self.assertIn("FileView", synchronized["components"]["schemas"])

    def test_sync_write_rejects_document_only_operation_without_writing(self):
        self._write(self.runtime_path, self._runtime_with_file_view())
        self._write(
            self.document_path,
            _document(
                paths={"/planned": {"post": {"operationId": "planned.post"}}},
                schemas={},
            ),
        )
        before = self.document_path.read_bytes()

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = sync_openapi_doc_coverage.main(
                [*self._command_args(), "--write"]
            )

        self.assertEqual(result, 2)
        self.assertIn(
            "document-only operation: POST /planned",
            output.getvalue(),
        )
        self.assertEqual(self.document_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
