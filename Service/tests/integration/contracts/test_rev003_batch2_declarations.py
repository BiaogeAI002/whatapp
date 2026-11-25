"""REV-003 batch2：声明层补录（必填头 + 已证漏码）的 RED→GREEN 锁。"""

import json
from pathlib import Path

LOCK_PATH = Path(__file__).resolve().parents[3] / "contracts" / "openapi.lock.json"
HANDWRITTEN_OPENAPI31_PATH = (
    Path(__file__).resolve().parents[4] / "docs" / "api" / "OPENAPI-31.json"
)

HEADER_CASES = (
    ("/api/v1/members/{member_id}", "patch", "/members/{id}", {"If-Match"}),
    (
        "/api/v1/organizations/{organization_id}",
        "patch",
        "/organizations/{id}",
        {"If-Match"},
    ),
    ("/api/v1/roles/{role_id}", "patch", "/roles/{id}", {"If-Match"}),
    (
        "/api/v1/tenants/{tenant_id}",
        "patch",
        "/tenants/{tenant_id}",
        {"If-Match"},
    ),
    (
        "/api/v1/support-access-requests/{id}/approve",
        "post",
        "/support-access-requests/{id}/approve",
        {"If-Match"},
    ),
    ("/api/v1/conversations/{id}", "patch", "/conversations/{id}", {"If-Match"}),
    (
        "/api/v1/conversations/{id}/assign",
        "post",
        "/conversations/{id}/assign",
        {"If-Match"},
    ),
    (
        "/api/v1/notification-logs/{notification_id}/retry",
        "post",
        "/notification-logs/{notification_id}/retry",
        {"If-Match", "Idempotency-Key"},
    ),
    (
        "/api/v1/privacy-requests/{request_id}/approve",
        "post",
        "/privacy-requests/{request_id}/approve",
        {"If-Match"},
    ),
    (
        "/api/v1/privacy-requests/{request_id}/reject",
        "post",
        "/privacy-requests/{request_id}/reject",
        {"If-Match"},
    ),
    (
        "/api/v1/members/invitations",
        "post",
        "/members/invitations",
        {"Idempotency-Key"},
    ),
    ("/api/v1/privacy-requests", "post", "/privacy-requests", {"Idempotency-Key"}),
)

CODE_CASES = (
    ("/api/v1/campaigns/{id}/validate", "post", "/campaigns/{id}/validate", "202"),
    ("/api/v1/message-templates/sync", "post", "/message-templates/sync", "202"),
    (
        "/api/v1/exports/{id}/download-tickets",
        "post",
        "/exports/{id}/download-tickets",
        "410",
    ),
    ("/api/v1/resource-grants", "post", "/resource-grants", "404"),
)


def _load() -> tuple[dict, dict]:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    handwritten = json.loads(HANDWRITTEN_OPENAPI31_PATH.read_text(encoding="utf-8"))
    return lock, handwritten


def _headers(operation: dict) -> dict[str, dict]:
    return {
        parameter["name"]: parameter
        for parameter in operation.get("parameters", [])
        if parameter.get("in") == "header"
    }


def test_batch2_required_headers_declared_in_lock_and_handwritten() -> None:
    lock, handwritten = _load()
    for lock_path, method, handwritten_path, expected in HEADER_CASES:
        for source, operation in (
            ("lock", lock["paths"][lock_path][method]),
            ("handwritten", handwritten["paths"][handwritten_path][method]),
        ):
            headers = _headers(operation)
            assert set(headers) == expected, (source, lock_path, set(headers))
            for name in expected:
                parameter = headers[name]
                assert parameter["required"] is True, (source, lock_path, name)
                assert parameter["schema"]["type"] == "string", (
                    source,
                    lock_path,
                    name,
                )
                if name == "Idempotency-Key":
                    # 只声明存在与格式；ASCII pattern 另记债务，不在本批声明。
                    assert parameter["schema"]["minLength"] == 16
                    assert parameter["schema"]["maxLength"] == 128


def test_batch2_missing_codes_declared_in_lock_and_handwritten() -> None:
    lock, handwritten = _load()
    for lock_path, method, handwritten_path, code in CODE_CASES:
        assert code in lock["paths"][lock_path][method]["responses"], (
            "lock",
            lock_path,
            code,
        )
        assert code in handwritten["paths"][handwritten_path][method]["responses"], (
            "handwritten",
            handwritten_path,
            code,
        )
