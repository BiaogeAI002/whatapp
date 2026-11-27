"""403 权限不足必拒：announcements 剩余三格（v8 口径）。

缺口来源（干净树、脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    TMPDIR=/var/tmp uv run --project Service python scripts/check_negative_coverage_status.py --json
    → 403.missing 里 announcements 相关三格：
      GET    /api/v1/announcements/organizations
      PATCH  /api/v1/announcements/{param}
      DELETE /api/v1/announcements/{param}
    GET /api/v1/announcements/{param} 已由 test_403_announcements.py 覆盖。

每格判据（三条缺一不可）：
1. 有效会话 + 缺该 op 的权限 → 403（不是 401；本用例不使用未登录会话）；
2. 错误体 code == "FORBIDDEN"，且不泄漏资源内容（无 data、details 为 None）；
3. 反证：同一 path/同一请求形状，换具备该 op 权限的 actor → 不是 403
   （GET 反证为 200，PATCH 反证为 200，DELETE 反证为 204），
   排除「路径写错」「权限判定被挪到资源查找之后」两种假 403。

写法约束：URL 与 HTTP 方法都写在调用点上（f-string 只放裸变量），
status_code 断言写在测试函数体内——v8 扫描器不认 helper 里的断言。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, idempotency_key: str | None = None, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _create_body(setup: dict) -> dict:
    return {
        "title": "权限样板公告",
        "body": "403 样板：只有 announcements.write 才能读写。",
        "organization_ids": [setup["org_a"]["id"]],
        "expires_at": (datetime.now(UTC) + timedelta(days=2))
        .isoformat()
        .replace("+00:00", "Z"),
    }


def _create(client, setup: dict, writer: dict) -> dict:
    response = client.post(
        "/api/v1/announcements",
        json=_create_body(setup),
        headers=_headers(writer, idempotency_key=f"403-sample-{uuid.uuid4().hex[:12]}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_organization_picker_forbidden_without_read_permission(
    client, announcement_setup, switch_actor
):
    denied = switch_actor(announcement_setup["actors"]["no_permission"])
    denied_response = client.get(
        "/api/v1/announcements/organizations",
        headers={**ORIGIN, "X-CSRF-Token": denied["csrf"]},
    )
    assert denied_response.status_code == 403, denied_response.text
    payload = denied_response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 反证：带 announcements.read 的 actor 同一 path → 200（不是 403/404）。
    reader = switch_actor(announcement_setup["actors"]["reader"])
    allowed = client.get(
        "/api/v1/announcements/organizations",
        headers={**ORIGIN, "X-CSRF-Token": reader["csrf"]},
    )
    assert allowed.status_code == 200, allowed.text


def test_patch_announcement_forbidden_without_write_permission(
    client, announcement_setup, switch_actor
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, announcement_setup, writer)
    announcement_id = created["id"]

    # 有效会话、有 announcements.read 但没有 announcements.write。
    reader = switch_actor(announcement_setup["actors"]["reader"])
    denied_response = client.patch(
        f"/api/v1/announcements/{announcement_id}",
        json={"title": "越权改名"},
        headers=_headers(reader, version=created["version"]),
    )
    assert denied_response.status_code == 403, denied_response.text
    payload = denied_response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 反证：同一 path、同一 body/If-Match，换有 write 的 actor → 200，
    # 且版本推进（说明被拒的那次确实没有落库）。
    writer_again = switch_actor(announcement_setup["actors"]["writer"])
    allowed = client.patch(
        f"/api/v1/announcements/{announcement_id}",
        json={"title": "合法改名"},
        headers=_headers(writer_again, version=created["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["title"] == "合法改名"


def test_stop_announcement_forbidden_without_write_permission(
    client, announcement_setup, switch_actor
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, announcement_setup, writer)
    announcement_id = created["id"]

    reader = switch_actor(announcement_setup["actors"]["reader"])
    denied_response = client.delete(
        f"/api/v1/announcements/{announcement_id}",
        headers=_headers(reader, version=created["version"]),
    )
    assert denied_response.status_code == 403, denied_response.text
    payload = denied_response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 反证：同一 path 换有 write 的 actor → 204，公告确实还能被合法停止。
    writer_again = switch_actor(announcement_setup["actors"]["writer"])
    allowed = client.delete(
        f"/api/v1/announcements/{announcement_id}",
        headers=_headers(writer_again, version=created["version"]),
    )
    assert allowed.status_code == 204, allowed.text
