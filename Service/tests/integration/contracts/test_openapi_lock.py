"""契约锁定：运行时 OpenAPI 必须等于锁定工件，漂移即红灯，防止后端改契约而客户端未更新。"""

import json
from pathlib import Path

from app.core.config import Settings
from app.main import create_app

LOCK_PATH = Path(__file__).resolve().parents[3] / "contracts" / "openapi.lock.json"
HANDWRITTEN_OPENAPI31_PATH = (
    Path(__file__).resolve().parents[4] / "docs" / "api" / "OPENAPI-31.json"
)


def test_lock_file_exists():
    assert LOCK_PATH.exists()


def test_handwritten_openapi31_covers_online_members():
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))
    path = handwritten["paths"]["/online-members"]["get"]
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    assert (
        path["operationId"]
        == lock["paths"]["/api/v1/online-members"]["get"]["operationId"]
    )
    assert path["security"] == [{"M": []}]
    assert {p["name"] for p in path["parameters"]} == {"limit"}
    schemas = handwritten["components"]["schemas"]
    view = schemas["OnlineMemberView"]
    assert set(view["required"]) == {
        "id",
        "display_name",
        "last_seen_at",
        "session_count",
    }
    assert set(view["properties"]) == set(view["required"])
    envelope = schemas["SingleEnvelope_list_OnlineMemberView__"]
    assert envelope["properties"]["data"]["items"]["$ref"].endswith("/OnlineMemberView")


def test_handwritten_openapi31_covers_recipient_previews():
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))
    preview = handwritten["paths"]["/campaigns/{id}/recipient-previews"]["get"]
    assert preview["security"] == [{"M": []}]
    assert {parameter["name"] for parameter in preview["parameters"]} == {
        "id",
        "contact_id",
        "limit",
        "cursor",
    }
    schemas = handwritten["components"]["schemas"]
    view = schemas["CampaignRecipientPreviewView"]
    assert set(view["required"]) == {
        "contact_id",
        "display_name",
        "phone_masked",
        "eligibility",
        "reason_code",
        "variables",
        "missing_variables",
        "snapshot_hash",
    }
    envelope = schemas["ListEnvelope_CampaignRecipientPreviewView_"]
    assert envelope["properties"]["data"]["items"]["$ref"].endswith(
        "/CampaignRecipientPreviewView"
    )


def test_openapi_matches_lock():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    app = create_app(Settings(app_env="test"))
    # 导出脚本使用 sort_keys=True；比较前规范化，避免字典级别顺序噪声
    current = app.openapi()
    assert current == schema, (
        "openapi 与锁定工件不一致：先运行 scripts/export_openapi.py 再提交双端变更"
    )


def test_platform_job_command_contract_is_p_only_and_has_no_create_delete():
    schema = create_app(Settings(app_env="test")).openapi()
    collection = schema["paths"]["/api/v1/platform-jobs"]
    detail = schema["paths"]["/api/v1/platform-jobs/{id}"]
    assert "post" not in collection
    assert "delete" not in detail

    cancel = schema["paths"]["/api/v1/platform-jobs/{id}/cancel"]["post"]
    retry = schema["paths"]["/api/v1/platform-jobs/{id}/retry"]["post"]
    assert {"200", "202", "403", "404", "409", "428"}.issubset(cancel["responses"])
    assert {"200", "202", "403", "404", "409", "428"}.issubset(retry["responses"])
    assert cancel["security"] and retry["security"]
    assert {
        parameter["name"] for parameter in cancel["parameters"]
    } == {"id", "If-Match"}
    assert {
        parameter["name"] for parameter in retry["parameters"]
    } == {"id", "If-Match", "Idempotency-Key"}


def test_handwritten_openapi31_covers_api21_platform_jobs():
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))
    runtime = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    handwritten_paths = handwritten["paths"]
    assert (
        f"端点总数：{len(handwritten_paths)} 路径"
        in handwritten["info"]["description"]
    )

    for path in (
        "/platform-jobs",
        "/platform-jobs/{id}",
        "/platform-jobs/{id}/cancel",
        "/platform-jobs/{id}/retry",
    ):
        assert path in handwritten_paths, path

    collection = handwritten_paths["/platform-jobs"]
    detail = handwritten_paths["/platform-jobs/{id}"]
    cancel_path = handwritten_paths["/platform-jobs/{id}/cancel"]
    retry_path = handwritten_paths["/platform-jobs/{id}/retry"]
    cancel = cancel_path["post"]
    retry = retry_path["post"]

    assert set(collection) == {"get"}
    assert set(detail) == {"get"}
    assert set(cancel_path) == {"post"}
    assert set(retry_path) == {"post"}
    assert "requestBody" not in cancel
    assert "requestBody" not in retry
    assert collection["get"]["security"] == [{"P": []}]
    assert detail["get"]["security"] == [{"P": []}]
    assert cancel["security"] == [{"P": []}]
    assert retry["security"] == [{"P": []}]

    runtime_list_params = {
        parameter["name"]
        for parameter in runtime["paths"]["/api/v1/platform-jobs"]["get"]["parameters"]
    }
    handwritten_list_params = {
        parameter["name"] for parameter in collection["get"]["parameters"]
    }
    assert handwritten_list_params == runtime_list_params

    command_codes = {
        "200",
        "202",
        "400",
        "401",
        "403",
        "404",
        "409",
        "422",
        "428",
        "429",
        "500",
        "503",
    }
    assert command_codes.issubset(cancel["responses"])
    assert command_codes.issubset(retry["responses"])

    schemas = handwritten["components"]["schemas"]
    view = schemas["PlatformJobView"]
    assert view["properties"]["has_retry_child"]["type"] == "boolean"
    assert view["properties"]["retry_of_job_id"]["anyOf"][0]["format"] == "uuid"
    assert view["properties"]["cancel_requested_at"]["anyOf"][0]["format"] == "date-time"
    assert "PlatformJobResourceView" in schemas
    assert "ListEnvelope_PlatformJobView_" in schemas
    assert "SingleEnvelope_PlatformJobView_" in schemas

    cancel_headers = {
        parameter["name"]
        for parameter in cancel.get("parameters", [])
        if parameter["in"] == "header"
    }
    retry_headers = {
        parameter["name"]
        for parameter in retry.get("parameters", [])
        if parameter["in"] == "header"
    }
    assert "If-Match" in cancel_headers
    assert {"If-Match", "Idempotency-Key"} <= retry_headers


def test_openapi_surfaces_cover_content_presets():
    for source in (HANDWRITTEN_OPENAPI31_PATH, LOCK_PATH):
        schema = json.loads(source.read_text(encoding="utf-8"))
        collection = schema["paths"]["/api/v1/content-presets"]
        detail = schema["paths"]["/api/v1/content-presets/{id}"]
        assert set(collection) == {"get", "post"}
        assert set(detail) == {"get", "patch", "delete"}
        assert {
            "ContentPresetView",
            "ContentPresetCreateRequest",
            "ContentPresetPatchRequest",
        } <= set(schema["components"]["schemas"])


def test_lock_contains_contract_surfaces():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    paths = schema["paths"]
    assert "/health" in paths and "/version" in paths
    assert "ErrorBody" in schema["components"]["schemas"]
    assert schema["paths"]["/health"]["get"]["responses"]["422"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/ErrorBody")
    assert "VersionInfo" in schema["components"]["schemas"]
    assert "HealthStatus" in schema["components"]["schemas"]
    retry = schema["paths"]["/api/v1/jobs/{job_id}/retry"]["post"]
    assert {"200", "202", "428"}.issubset(retry["responses"])
    assert (
        retry["responses"]["200"]["content"]["application/json"]["schema"]
        == retry["responses"]["202"]["content"]["application/json"]["schema"]
    )
    cancel = schema["paths"]["/api/v1/jobs/{job_id}/cancel"]["post"]
    assert {"200", "202", "428"}.issubset(cancel["responses"])
    assert (
        cancel["responses"]["200"]["content"]["application/json"]["schema"]
        == cancel["responses"]["202"]["content"]["application/json"]["schema"]
    )
    assert "cancel_requested_at" in schema["components"]["schemas"]["JobView"]["properties"]


def test_hand_openapi_media_ticket_includes_csrf_precondition():
    schema = json.loads(
        (
            Path(__file__).resolve().parents[3]
            / ".."
            / "docs"
            / "api"
            / "OPENAPI-31.json"
        ).read_text(encoding="utf-8")
    )
    operation = schema["paths"]["/messages/{id}/attachment-tickets"]["post"]
    # G10：票据签发不做 If-Match 前置，428 不再随共享错误集下发。
    assert {"400", "403", "422", "429", "503"}.issubset(operation["responses"])
    assert "428" not in operation["responses"]
    assert "410" not in operation["responses"]


def test_openapi_info_version_matches_version_endpoint():
    # /version 响应的 api_version 与 OpenAPI info.version 联动：升版本必须同源一致
    from starlette.testclient import TestClient

    app = create_app(Settings(app_env="test"))
    runtime = app.openapi()
    resp = TestClient(app).get("/version")
    assert resp.json()["api_version"] == runtime["info"]["version"]


def test_privacy_request_contract_exposes_review_and_approval_outcomes():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    collection = schema["paths"]["/api/v1/privacy-requests"]
    detail = schema["paths"]["/api/v1/privacy-requests/{request_id}"]["get"]
    approve = schema["paths"]["/api/v1/privacy-requests/{request_id}/approve"]["post"]
    reject = schema["paths"]["/api/v1/privacy-requests/{request_id}/reject"]["post"]

    assert {"200", "409", "422"}.issubset(collection["get"]["responses"])
    assert {"200", "201", "409", "422"}.issubset(collection["post"]["responses"])
    assert {"200", "404", "422"}.issubset(detail["responses"])
    # G10：集合/详情不要求 If-Match，428 只出现在 approve/reject。
    for operation in (collection["get"], collection["post"], detail):
        assert "428" not in operation["responses"]
    assert {"202", "403", "404", "409", "422", "428"}.issubset(
        approve["responses"]
    )
    assert {"200", "403", "404", "409", "422", "428"}.issubset(
        reject["responses"]
    )
    assert (
        approve["responses"]["202"]["content"]["application/json"]["schema"]["$ref"]
        .endswith("/SingleEnvelope_PrivacyApprovalView_")
    )


def test_privacy_export_contract_exposes_status_and_ticket_surfaces():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    status = schema["paths"]["/api/v1/privacy-requests/{request_id}/export"]["get"]
    ticket = schema["paths"][
        "/api/v1/privacy-requests/{request_id}/download-tickets"
    ]["post"]

    assert {"200", "403", "404", "409", "422"}.issubset(status["responses"])
    assert {"200", "403", "404", "409", "422"}.issubset(ticket["responses"])
    # G10：导出状态与票据签发不要求 If-Match。
    for operation in (status, ticket):
        assert "428" not in operation["responses"]
    assert (
        status["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        .endswith("/SingleEnvelope_PrivacyExportView_")
    )
    assert (
        ticket["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        .endswith("/SingleEnvelope_DownloadTicketView_")
    )


def test_platform_audit_contract_is_p_only_and_sanitized():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    operation = schema["paths"]["/api/v1/platform-audit-logs"]["get"]
    view = schema["components"]["schemas"]["PlatformAuditLogView"]

    assert operation["security"] == [{"P": []}]
    assert {
        parameter["name"] for parameter in operation["parameters"]
    } == {
        "action",
        "target_tenant_id",
        "from",
        "to",
        "result",
        "limit",
        "cursor",
    }
    assert view["properties"]["redacted_metadata"]["additionalProperties"] is True
    assert "username" not in view["properties"]
    assert "email" not in view["properties"]
    assert "password" not in view["properties"]


def test_notification_contract_exposes_logs_and_controlled_retry():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    collection = schema["paths"]["/api/v1/notification-logs"]["get"]
    retry = schema["paths"]["/api/v1/notification-logs/{notification_id}/retry"]["post"]
    view = schema["components"]["schemas"]["NotificationLogView"]

    assert collection["security"] == [{"M": []}]
    assert {"200", "401", "403", "422", "429", "503"}.issubset(
        collection["responses"]
    )
    assert {"202", "401", "403", "409", "422", "428", "429", "503"}.issubset(
        retry["responses"]
    )
    assert "payload_ciphertext" not in view["properties"]
    assert "destination_masked" in view["properties"]
    assert "attempts" in view["properties"]


def test_manual_reconciliation_contract_is_m_only_and_evidence_bounded():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    operation = schema["paths"]["/api/v1/messages/{id}/reconciliation"]["post"]
    request = schema["components"]["schemas"]["ManualMessageReconciliationRequest"]
    result = schema["components"]["schemas"]["MessageReconciliationResult"]
    message = schema["components"]["schemas"]["MessageView"]

    assert operation["security"] == [{"M": []}]
    assert {
        parameter["name"] for parameter in operation["parameters"]
    } == {"id", "If-Match", "Idempotency-Key"}
    assert request["additionalProperties"] is False
    assert request["properties"]["target_status"]["enum"] == [
        "accepted",
        "delivered",
        "read",
        "failed",
    ]
    assert request["properties"]["evidence_kind"]["enum"] == [
        "provider_export",
        "support_ticket",
    ]
    assert set(result["properties"]) == {"message", "reconciliation"}
    assert "reconciliation_required" in message["properties"]
    assert {"401", "403", "404", "409", "422", "428"}.issubset(
        operation["responses"]
    )


def test_f11_01a_handwritten_contract_preserves_partial_scope_and_headers():
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))
    paths = handwritten["paths"]
    for path in (
        "/message-templates",
        "/message-templates/{id}",
        "/message-templates/sync",
        "/campaigns",
        "/campaigns/{id}",
        "/campaigns/{id}/validate",
        "/campaigns/{campaign_id}/validations/{validation_id}",
    ):
        assert path in paths

    assert paths["/message-templates"]["get"]["security"] == [{"M": []}]
    assert paths["/message-templates/sync"]["post"]["security"] == [{"M": []}]
    assert paths["/campaigns"]["get"]["security"] == [{"M": []}]
    assert paths["/campaigns"]["post"]["security"] == [{"M": []}]
    assert {
        parameter["name"]
        for parameter in paths["/campaigns/{id}/validate"]["post"]["parameters"]
    } == {"id", "If-Match", "Idempotency-Key"}
    schemas = handwritten["components"]["schemas"]
    assert {"MessageTemplateView", "CampaignView", "CampaignValidationView"} <= set(
        schemas
    )
    assert "schedule" not in paths["/campaigns"]


def test_branding_settings_contract_exposes_per_key_and_revision_surfaces():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    active = schema["paths"]["/api/v1/settings/{namespace}"]["get"]
    candidate = schema["paths"]["/api/v1/settings/{namespace}/{key}"]["put"]
    revisions = schema["paths"]["/api/v1/settings/{namespace}/revisions"]["get"]
    validate = schema["paths"]["/api/v1/settings/{namespace}/validate"]["post"]
    activate = schema["paths"]["/api/v1/settings/{namespace}/activate"]["post"]

    assert active["security"] == [{"M": []}]
    assert revisions["security"] == [{"M": []}]
    assert candidate["responses"]["201"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/SingleEnvelope_SettingCandidateView_")
    assert revisions["responses"]["200"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/ListEnvelope_SettingRevisionSummaryView_")
    assert validate["responses"]["202"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/SingleEnvelope_JobView_")
    assert activate["responses"]["200"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/SingleEnvelope_SettingNamespaceView_")
    assert "/api/v1/settings/branding" not in schema["paths"]


def test_rev003_implemented_headers_are_declared_in_lock_and_handwritten():
    """REV-003：实现强制读取的 If-Match/幂等键必须在 lock 与手写契约声明。

    这些头由 `_if_match_version`/`_require_idempotency_key` 在运行时强制，
    但不声明进 OpenAPI 时生成的 SDK/类型不会要求调用方携带，属于“行为有、
    契约无”的保真缺口；本测试锁住两源 header 的 in/required/schema 与缺头
    可达响应码，防止回归成 required=false 或只留名字的假声明。
    """
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))

    def header(operation: dict, name: str) -> dict:
        matches = [
            parameter
            for parameter in operation.get("parameters", [])
            if parameter.get("in") == "header" and parameter.get("name") == name
        ]
        assert len(matches) == 1, (name, operation.get("parameters"))
        return matches[0]

    def assert_headers(
        lock_operation: dict,
        handwritten_operation: dict,
        expected: set[str],
    ) -> None:
        lock_names = {
            parameter["name"]
            for parameter in lock_operation.get("parameters", [])
            if parameter.get("in") == "header"
        }
        handwritten_names = {
            parameter["name"]
            for parameter in handwritten_operation.get("parameters", [])
            if parameter.get("in") == "header"
        }
        assert lock_names == expected, lock_names
        assert handwritten_names == expected, handwritten_names
        for name in expected:
            for operation in (lock_operation, handwritten_operation):
                parameter = header(operation, name)
                assert parameter["in"] == "header"
                assert parameter["required"] is True
                assert parameter["schema"]["type"] == "string"

    def assert_idempotency_key(operation: dict) -> None:
        schema = header(operation, "Idempotency-Key")["schema"]
        assert schema["minLength"] == 16
        assert schema["maxLength"] == 128

    runtime_cancel = lock["paths"]["/api/v1/jobs/{job_id}/cancel"]["post"]
    runtime_retry = lock["paths"]["/api/v1/jobs/{job_id}/retry"]["post"]
    handwritten_cancel = handwritten["paths"]["/jobs/{job_id}/cancel"]["post"]
    handwritten_retry = handwritten["paths"]["/jobs/{job_id}/retry"]["post"]

    assert_headers(runtime_cancel, handwritten_cancel, {"If-Match"})
    assert_headers(runtime_retry, handwritten_retry, {"If-Match", "Idempotency-Key"})

    # 缺头可达码：cancel 缺 If-Match -> 428；retry 有版本头但缺幂等键 -> 400
    for operation in (runtime_cancel, handwritten_cancel):
        assert "428" in operation["responses"]
    for operation in (runtime_retry, handwritten_retry):
        assert "400" in operation["responses"]

    # retry 与 rotate 的幂等键：两源都必须是 16-128 字符
    for operation in (
        runtime_retry,
        handwritten_retry,
        lock["paths"]["/api/v1/api-keys/{id}/rotate"]["post"],
        handwritten["paths"]["/api-keys/{id}/rotate"]["post"],
    ):
        assert_idempotency_key(operation)

    runtime_patch = lock["paths"]["/api/v1/connections/{id}"]["patch"]
    handwritten_patch = handwritten["paths"]["/connections/{id}"]["patch"]
    assert_headers(runtime_patch, handwritten_patch, {"If-Match"})
    assert "428" in runtime_patch["responses"]
    assert "428" in handwritten_patch["responses"]

    runtime_onboarding = lock["paths"]["/api/v1/connections/{id}/onboarding"]["post"]
    handwritten_onboarding = handwritten["paths"]["/connections/{id}/onboarding"]["post"]
    assert "200" in runtime_onboarding["responses"]
    assert "200" in handwritten_onboarding["responses"]

    runtime_conversations = lock["paths"]["/api/v1/conversations"]["post"]
    handwritten_conversations = handwritten["paths"]["/conversations"]["post"]
    assert "200" in runtime_conversations["responses"]
    assert "200" in handwritten_conversations["responses"]
    # POST /conversations 不做 If-Match CAS：只此 operation 不声明 428
    assert "428" not in runtime_conversations["responses"]
    assert "428" not in handwritten_conversations["responses"]

    runtime_file_delete = lock["paths"]["/api/v1/files/{id}"]["delete"]
    handwritten_file_delete = handwritten["paths"]["/files/{id}"]["delete"]
    assert_headers(
        runtime_file_delete,
        handwritten_file_delete,
        {"If-Match", "Idempotency-Key"},
    )
    for operation in (runtime_file_delete, handwritten_file_delete):
        assert "428" in operation["responses"]

    assert_headers(
        lock["paths"]["/api/v1/api-keys/{id}/rotate"]["post"],
        handwritten["paths"]["/api-keys/{id}/rotate"]["post"],
        {"If-Match", "Idempotency-Key"},
    )


def test_public_surface_declares_error_envelopes_and_session_body():
    """F07.01-B 公开面：错误响应带 ErrorBody 封套、签发端点登记 requestBody。

    2026-12-01 Arch 终审发现：`ERROR_RESPONSES = {401: {}, ...}` 让锁里只剩
    description；`POST /public/visitor-sessions` 手写 `request.json()` 让 FastAPI
    不登记 body。两者都会让生成的客户端错误类型/请求体为空。这里把六条公开
    operation 的这两点双向钉死（锁 = 运行时导出，手写 = 人工契约）。
    """

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))
    error_body = "#/components/schemas/ErrorBody"
    operations = {
        ("post", "/public/visitor-sessions"),
        ("post", "/public/visitor-sessions/resume"),
        ("post", "/public/inquiries"),
        ("get", "/public/conversations/{conversation_id}/messages"),
        ("post", "/public/conversations/{conversation_id}/messages"),
        ("post", "/public/conversations/{conversation_id}/read"),
    }
    for method, path in sorted(operations):
        runtime = lock["paths"][path][method]
        hand = handwritten["paths"][path][method]
        for status in (401, 404, 409, 422, 429):
            key = str(status)
            schema = runtime["responses"][key]["content"]["application/json"]["schema"]
            assert schema == {"$ref": error_body}, (path, status, schema)
            assert hand["responses"][key] == {
                "$ref": f"#/components/responses/Err{status}"
            }, (path, status, hand["responses"][key])

    # 签发端点必须有 requestBody，且两端都指向 VisitorSessionCreate。
    runtime_issue = lock["paths"]["/public/visitor-sessions"]["post"]
    hand_issue = handwritten["paths"]["/public/visitor-sessions"]["post"]
    for operation in (runtime_issue, hand_issue):
        body_ref = operation["requestBody"]["content"]["application/json"]["schema"]
        assert body_ref == {"$ref": "#/components/schemas/VisitorSessionCreate"}
        assert operation["requestBody"]["required"] is True

    # 首条咨询与发消息可能 201（新建）或 200（重放），两源都要写全。
    for path in (
        "/public/inquiries",
        "/public/conversations/{conversation_id}/messages",
    ):
        for document in (lock, handwritten):
            operation = document["paths"][path]["post"]
            assert {"200", "201"} <= set(operation["responses"]), (path, document)
