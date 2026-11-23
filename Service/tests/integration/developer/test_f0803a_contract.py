"""F08.03-A static developer artifacts contract."""

import json
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]


def test_specification_download_requires_permission_and_returns_fixed_artifact(
    client,
    developer_operator,
):
    developer_operator(codes=("api_keys.read",))
    response = client.get("/api/v1/developer/specification")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["etag"]
    assert response.headers["x-content-sha256"] in response.headers["etag"]
    assert response.content == (REPOSITORY_ROOT / "docs/api/OPENAPI-31.json").read_bytes()
    document = json.loads(response.content)
    assert document["openapi"] == "3.1.0"
    assert document["paths"]


def test_demo_download_is_placeholder_only_and_requires_permission(
    client,
    developer_operator,
):
    developer_operator(codes=("api_keys.read",))
    response = client.get("/api/v1/developer/demo")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["etag"]
    body = response.json()
    assert body["version"] == "f08.03a"
    assert body["base_url"] == "/api/v1"
    assert "secret" not in response.text.lower()
    assert "cookie" not in response.text.lower()


def test_developer_downloads_require_api_keys_read(client, developer_operator):
    # 用无关管理权限触发管理员 MFA 登录，但仍明确缺少 api_keys.read。
    developer_operator(codes=("connections.read", "members.update"))
    assert client.get("/api/v1/developer/specification").status_code == 403
    assert client.get("/api/v1/developer/demo").status_code == 403
