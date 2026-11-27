"""404 资源不存在：keyword-rules PATCH / DELETE（404 缺口样板，v8 口径）。

判据：
1. 有效会话 + `keyword_rules.write` + 合法 CSRF/If-Match，只让资源不存在 → 404
   `RESOURCE_NOT_FOUND`，无 data、details 为 None；
2. 反证：同一 path 换成真实存在的规则 → 200 / 204，排除「被权限或版本门挡掉」；
3. 404 出处（权限 `keywords/api.py:174/:208` → `_if_match_version` 之后）：
   - PATCH  `app/modules/keywords/service.py:1058`（`patch_keyword_rule`）
   - DELETE `app/modules/keywords/service.py:1093`（`disable_keyword_rule`）
   两处都是 `select ... where tenant_id/id` 查不到后抛 RESOURCE_NOT_FOUND。

写法约束：URL 与方法写在调用点，status_code 断言在测试函数体内。
"""

import uuid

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


def _create_rule(client, actor: dict) -> dict:
    response = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "404 样板", "mode": "contains", "enabled": True},
        headers=_headers(actor, idempotency_key=f"nf-kw-{uuid.uuid4().hex[:12]}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_patch_absent_keyword_rule_is_404(client, keyword_setup):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    absent_id = str(uuid.uuid4())

    missing = client.patch(
        f"/api/v1/keyword-rules/{absent_id}",
        json={"phrase": "不存在的规则"},
        headers=_headers(actor, version=1),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 反证：同一 path 换成真实存在的规则 → 200。
    created = _create_rule(client, actor)
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    allowed = client.patch(
        f"/api/v1/keyword-rules/{created['id']}",
        json={"phrase": "存在的规则"},
        headers=_headers(actor, version=created["rule_version"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_delete_absent_keyword_rule_is_404(client, keyword_setup):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    absent_id = str(uuid.uuid4())

    missing = client.delete(
        f"/api/v1/keyword-rules/{absent_id}",
        headers=_headers(actor, version=1),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 反证：真实存在的规则可被同一 actor 正常停用 → 204。
    created = _create_rule(client, actor)
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    allowed = client.delete(
        f"/api/v1/keyword-rules/{created['id']}",
        headers=_headers(actor, version=created["rule_version"]),
    )
    assert allowed.status_code == 204, allowed.text
