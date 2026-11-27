"""404 资源不存在：announcements PATCH / DELETE（404 缺口样板，v8 口径）。

判据（每条都要同时成立）：
1. 有效会话 + 具备该 op 权限 + 合法 If-Match/CSRF，**只让资源不存在** → 404
   `RESOURCE_NOT_FOUND`，且不泄漏数据（无 data、details 为 None）；
2. 反证：同一 path 换成真实存在的公告 → 200 / 204，证明 404 是「查不到」
   而不是被会话/权限/版本门提前挡掉；
3. 404 出处：`_member_context`（权限）→ `_if_match_version`（格式）之后，
   进入 `announcements/service.py:299-313` 的 `_locked_row` 抛
   RESOURCE_NOT_FOUND（PATCH/DELETE 共用该 helper）。

写法约束：URL 与 HTTP 方法写在调用点（f-string 只放裸变量），
status_code 断言写在测试函数体内（v8 扫描器不认 helper 里的断言）。
"""

import uuid
from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}


def _headers(
    actor: dict, *, idempotency_key: str | None = None, version: int | None = None
) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _create(client, setup: dict, writer: dict) -> dict:
    body = {
        "title": "404 样板公告",
        "body": "资源不存在时必须 404，而不是被权限门挡成 403。",
        "organization_ids": [setup["org_a"]["id"]],
        "expires_at": (datetime.now(UTC) + timedelta(days=1))
        .isoformat()
        .replace("+00:00", "Z"),
    }
    response = client.post(
        "/api/v1/announcements",
        json=body,
        headers=_headers(writer, idempotency_key=f"nf-ann-{uuid.uuid4().hex[:12]}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_patch_absent_announcement_is_404(client, announcement_setup, switch_actor):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, announcement_setup, writer)

    # 反证先行：同一 actor、同一请求形状，真实存在的公告 → 200（版本推进到 2）。
    writer = switch_actor(announcement_setup["actors"]["writer"])
    allowed = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={"title": "存在的公告"},
        headers=_headers(writer, version=created["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    current_version = allowed.json()["data"]["version"]

    # 只把 id 换成不存在的公告；租户内确实已有公告，所以 404 只能来自「查不到该 id」。
    absent_id = str(uuid.uuid4())
    missing = client.patch(
        f"/api/v1/announcements/{absent_id}",
        json={"title": "不存在的公告"},
        headers=_headers(writer, version=current_version),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_delete_absent_announcement_is_404(client, announcement_setup, switch_actor):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    removable = _create(client, announcement_setup, writer)
    surviving = _create(client, announcement_setup, writer)

    # 反证先行：真实存在的公告可被同一 actor 正常停止 → 204。
    writer = switch_actor(announcement_setup["actors"]["writer"])
    allowed = client.delete(
        f"/api/v1/announcements/{removable['id']}",
        headers=_headers(writer, version=removable["version"]),
    )
    assert allowed.status_code == 204, allowed.text

    # 租户内仍有一条同租户公告，但 id 不存在；404 只能来自「查不到该 id」。
    absent_id = str(uuid.uuid4())
    missing = client.delete(
        f"/api/v1/announcements/{absent_id}",
        headers=_headers(writer, version=surviving["version"]),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload
