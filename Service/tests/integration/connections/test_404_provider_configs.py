"""F05/T03 渠道配置 —— 404 一格：未知 id 的 DELETE /provider-configs/{id}。

出口层级（L2 资源取行）：
  * `service.delete_provider_config` 按 `(tenant_id, id)` 取行，`None` → 404「渠道配置不存在」
    （`app/modules/connections/service.py:39/…`）。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话
     （`connections.update` 不在 `ADMIN_PERMISSIONS` 里，所以登录是 200 直发、无 TOTP）。
  2. `_guard(request, "connections.update", mutation=True)` → 缺权限 403 + Origin/CSRF；
     actor 持该码并带对 Origin 与 X-CSRF-Token。
  3. 422 参数门：`id` 用合法 UUID。
  取行之后还有「仍被连接使用」的引用门（409），只对取得到行生效，
  未知 id 必然先落 404。

正向对照：先用同一 actor 建一条渠道配置（`POST /provider-configs`，201），
再把同一路径的 id 换成它 → 204（无响应体），证明 404 来自取行而不是别的门。
"""

import uuid

_ORIGIN = {"Origin": "http://testserver"}
_MESSAGE = "渠道配置不存在"

_CODES = ("connections.read", "connections.create", "connections.update")


def _headers(csrf: str) -> dict:
    return {**_ORIGIN, "X-CSRF-Token": csrf}


def test_delete_unknown_provider_config_returns_not_found(client, seed_operator):
    _, csrf = seed_operator(codes=_CODES)

    response = client.delete(
        f"/api/v1/provider-configs/{uuid.uuid4()}", headers=_headers(csrf)
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：建一条真实渠道配置再删 → 201 / 204。
    created = client.post(
        "/api/v1/provider-configs",
        json={"name": f"404-{uuid.uuid4().hex[:8]}", "provider": "evolution"},
        headers=_headers(csrf),
    )
    assert created.status_code == 201, created.text
    provider_id = created.json()["data"]["id"]

    allowed = client.delete(
        f"/api/v1/provider-configs/{provider_id}", headers=_headers(csrf)
    )
    assert allowed.status_code == 204, allowed.text
