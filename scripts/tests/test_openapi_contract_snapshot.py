"""Lock the reviewed contract surface of the 42 AUD-04 baseline operations."""

import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT_PATH = ROOT / "docs/api/OPENAPI-31.json"
RUNTIME_LOCK_PATH = ROOT / "Service/contracts/openapi.lock.json"
DEFAULT_BASE_PATH = "/api/v1"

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

BASELINE_OPERATIONS = (
    PUBLIC_OPERATIONS | P_ONLY_OPERATIONS | M_ONLY_OPERATIONS
)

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

HTTP_METHODS = {
    "get",
    "put",
    "post",
    "delete",
    "patch",
    "head",
    "options",
    "trace",
}
PATH_PARAMETER = re.compile(r"\{[^{}]+\}")
STRUCTURAL_OPERATION_FIELDS = (
    "operationId",
    "parameters",
    "requestBody",
    "responses",
    "security",
)
PROSE_FIELDS = {
    "description",
    "summary",
    "title",
    "example",
    "examples",
    "externalDocs",
}


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _document():
    return _load(DOCUMENT_PATH)


def _runtime_lock():
    return _load(RUNTIME_LOCK_PATH)


def _base_path(document):
    for server in document.get("servers", []):
        if not isinstance(server, dict):
            continue
        url = server.get("url")
        if isinstance(url, str):
            return urlsplit(url).path.rstrip("/")
    return ""


def _normalized_path(path, base_path):
    if base_path:
        if path == base_path:
            path = "/"
        elif path.startswith(f"{base_path}/"):
            path = path[len(base_path) :]
    return PATH_PARAMETER.sub("{}", path) or "/"


def _operations(document):
    base_path = _base_path(document) or DEFAULT_BASE_PATH
    result = {}
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if method.lower() in HTTP_METHODS:
                key = (method.upper(), _normalized_path(path, base_path))
                result[key] = operation
    return result


def _require_operations(test, operations, required):
    missing = required - set(operations)
    if missing:
        formatted = ", ".join(
            f"{method} {path}" for method, path in sorted(missing)
        )
        test.fail(
            f"document is missing {len(missing)} required operations: {formatted}"
        )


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


def _without_prose(value):
    if isinstance(value, dict):
        return {
            key: _without_prose(child)
            for key, child in value.items()
            if key not in PROSE_FIELDS
        }
    if isinstance(value, list):
        return [_without_prose(child) for child in value]
    return value


def _operation_structure(operation):
    return {
        field: _without_prose(operation[field])
        for field in STRUCTURAL_OPERATION_FIELDS
        if field in operation
    }


def _property_names(value):
    names = set()
    if isinstance(value, dict):
        properties = value.get("properties")
        if isinstance(properties, dict):
            names.update(properties)
        for child in value.values():
            names.update(_property_names(child))
    elif isinstance(value, list):
        for child in value:
            names.update(_property_names(child))
    return names


class OpenAPIContractSnapshotTests(unittest.TestCase):
    def test_baseline_inventory_is_exactly_42_operations(self):
        self.assertEqual(len(BASELINE_OPERATIONS), 42)
        self.assertEqual(set(EXPECTED_SUCCESS_RESPONSES), BASELINE_OPERATIONS)

    def test_baseline_operations_match_runtime_structure(self):
        document_operations = _operations(_document())
        runtime_operations = _operations(_runtime_lock())
        _require_operations(self, document_operations, BASELINE_OPERATIONS)
        _require_operations(self, runtime_operations, BASELINE_OPERATIONS)

        for key in sorted(BASELINE_OPERATIONS):
            with self.subTest(operation=key):
                self.assertEqual(
                    _operation_structure(document_operations[key]),
                    _operation_structure(runtime_operations[key]),
                    "operationId, parameters, requestBody, responses and "
                    "security must match the runtime lock after prose is ignored",
                )

    def test_newly_covered_auth_groups_are_exact(self):
        operations = _operations(_document())
        _require_operations(self, operations, BASELINE_OPERATIONS)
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
        _require_operations(self, operations, BASELINE_OPERATIONS)
        mismatches = {}
        for key, (status, expected_ref) in EXPECTED_SUCCESS_RESPONSES.items():
            self.assertIn(status, operations[key]["responses"])
            actual = _success_ref(operations[key], status)
            if actual != expected_ref:
                mismatches[key] = (expected_ref, actual)
        self.assertEqual(mismatches, {})

    def test_request_schemas_are_exact(self):
        operations = _operations(_document())
        _require_operations(self, operations, BASELINE_OPERATIONS)
        actual = {
            key: _schema_refs(operation.get("requestBody", {}))
            for key, operation in operations.items()
            if key in BASELINE_OPERATIONS and "requestBody" in operation
        }
        self.assertEqual(actual, EXPECTED_REQUEST_SCHEMAS)

    def test_error_responses_use_the_shared_error_schema(self):
        operations = _operations(_document())
        _require_operations(self, operations, BASELINE_OPERATIONS)
        mismatches = {}
        for key in BASELINE_OPERATIONS:
            operation = operations[key]
            for status, response in operation["responses"].items():
                if not status.startswith(("4", "5")):
                    continue
                refs = _schema_refs(response)
                if refs != {"ErrorBody"}:
                    mismatches[(key, status)] = sorted(refs)
        self.assertEqual(mismatches, {})

    def test_public_health_and_version_have_no_security_requirement(self):
        operations = _operations(_document())
        _require_operations(self, operations, PUBLIC_OPERATIONS)
        for key in PUBLIC_OPERATIONS:
            self.assertNotIn("security", operations[key])

    def test_platform_jobs_are_p_only(self):
        operations = _operations(_document())
        _require_operations(self, operations, P_ONLY_OPERATIONS)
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
            if schema_name not in schemas:
                self.fail(f"document is missing schema: {schema_name}")
            properties = schemas[schema_name].get("properties", {})
            self.assertEqual(set(properties) & forbidden, set())

    def test_platform_job_view_exposes_no_tenant_or_lease_fields(self):
        schemas = _document()["components"]["schemas"]
        if "PlatformJobView" not in schemas:
            self.fail("document is missing schema: PlatformJobView")
        properties = schemas["PlatformJobView"].get("properties", {})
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
            if schema_name not in schemas:
                self.fail(f"document is missing schema: {schema_name}")
            exposed = {
                name
                for name in _property_names(schemas[schema_name])
                if name.lower() in forbidden
                or set(name.lower().split("_")) & forbidden
            }
            self.assertEqual(exposed, set(), schema_name)


    def test_platform_job_response_descriptions_preserved(self):
        document = _document()
        errors = {
            "400": "坏请求（基础语义码 bad_request）",
            "401": "未认证（unauthenticated）",
            "403": "无权限（forbidden）",
            "404": "不存在（not_found）",
            "409": "状态冲突（STATE_CONFLICT 或业务冲突码，If-Match/幂等冲突）",
            "422": "参数校验失败（validation_error）",
            "429": "限流（rate_limited）",
            "500": "内部错误（internal）",
            "503": "服务暂不可用（SERVICE_UNAVAILABLE）",
        }
        expected = {
            "/platform-jobs": {
                "200": "平台任务列表；响应 Cache-Control: private, no-store",
                **errors,
            },
            "/platform-jobs/{id}": {
                "200": "平台任务；响应 Cache-Control: private, no-store",
                **errors,
            },
        }
        for path, responses in expected.items():
            operation = document["paths"][path]["get"]
            for code, description in responses.items():
                self.assertEqual(
                    operation["responses"][code]["description"],
                    description,
                    f"{path} {code}",
                )


if __name__ == "__main__":
    unittest.main()
