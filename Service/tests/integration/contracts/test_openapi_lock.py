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


def test_openapi_matches_lock():
    schema = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    app = create_app(Settings(app_env="test"))
    # 导出脚本使用 sort_keys=True；比较前规范化，避免字典级别顺序噪声
    current = app.openapi()
    assert current == schema, (
        "openapi 与锁定工件不一致：先运行 scripts/export_openapi.py 再提交双端变更"
    )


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

    assert {"200", "409", "422", "428"}.issubset(
        collection["get"]["responses"]
    )
    assert {"200", "201", "409", "422", "428"}.issubset(
        collection["post"]["responses"]
    )
    assert {"200", "404", "422", "428"}.issubset(detail["responses"])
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

    assert {"200", "403", "404", "409", "422", "428"}.issubset(
        status["responses"]
    )
    assert {"200", "403", "404", "409", "422", "428"}.issubset(
        ticket["responses"]
    )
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
