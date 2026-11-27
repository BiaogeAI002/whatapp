"""404 资源不存在：settings 四格（v8 口径，main 14e8cc5 现数）。

用例对象来自扫描器 `404.missing`：

    PUT  /api/v1/settings/{namespace}/{key}
    GET  /api/v1/settings/{namespace}/revisions
    POST /api/v1/settings/{namespace}/activate
    POST /api/v1/settings/{namespace}/rollback

判据：有效会话 + 该 op 权限 + 合法 CSRF/If-Match/Idempotency-Key/body，
**只让资源不存在** → 404 `RESOURCE_NOT_FOUND`、无 `data`、`details is None`。

404 出处：
* PUT 未知命名空间   → `settings/registry.py:132` `namespace_spec` → `"配置命名空间不存在"`；
  （实测：已命名空间 + 未知 key 走 422 `VALIDATION_FAILED`"配置项不存在"，不是 404，
  故本格改用未知命名空间触发）
* GET revisions 未知命名空间 → 同一处 `namespace_spec`；
* activate 未知候选版本 → `settings/service.py:110` `_revision` → `"配置候选不存在"`
  （`activate_candidate` 先 `_require_head` 拿锁、校验 If-Match，再查修订）；
* rollback 未知目标版本 → 同一处 `_revision` → `"配置候选不存在"`
  （`rollback_candidate` 同样先 head/版本，再 `_revision(target_version)`）。

每格配存在性反证：同 path、同请求形状，只把不存在的资源换成真实资源 → 2xx
（PUT 201、revisions 200、activate 200、rollback 201）。

写法约束：URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
注：本文件的 404 断言同时校验用户可见文案——**依赖文案，改文案时同步改这里**。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
KEY_NOT_FOUND = "配置项不存在"  # 实测只在 422 VALIDATION_FAILED 上出现，不用于 404 断言
NAMESPACE_NOT_FOUND = "配置命名空间不存在"
CANDIDATE_NOT_FOUND = "配置候选不存在"


def _headers(actor: dict, *, version: int | None = None, key: str | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    if key is not None:
        value["Idempotency-Key"] = key
    return value


def _assert_not_found(response, message: str) -> None:
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == message, payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def _create(client, actor: dict, *, key: str, value: str, version: int) -> int:
    created = client.put(
        f"/api/v1/settings/branding/{key}",
        json={"value": value},
        headers=_headers(
            actor, version=version, key=f"nf-set-{uuid.uuid4().hex[:12]}"
        ),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]["candidate_version"]


def _validate(client, actor: dict, candidate_version: int) -> None:
    validated = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": candidate_version},
        headers=_headers(actor, key=f"nf-val-{uuid.uuid4().hex[:12]}"),
    )
    assert validated.status_code == 202, validated.text
    assert validated.json()["data"]["status"] == "succeeded", validated.text


def test_put_unknown_namespace_is_404(client, settings_setup, switch_settings_actor):
    writer = switch_settings_actor(settings_setup["writer"])

    allowed = client.put(
        "/api/v1/settings/branding/system_name",
        json={"value": "404 合成品牌名"},
        headers=_headers(writer, version=1, key=f"nf-set-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code == 201, allowed.text

    missing = client.put(
        "/api/v1/settings/no-such-namespace-404/system_name",
        json={"value": "404 合成品牌名"},
        headers=_headers(writer, version=1, key=f"nf-set-{uuid.uuid4().hex[:12]}"),
    )
    _assert_not_found(missing, NAMESPACE_NOT_FOUND)


def test_revisions_of_unknown_namespace_is_404(
    client, settings_setup, switch_settings_actor
):
    reader = switch_settings_actor(settings_setup["reader"])

    allowed = client.get("/api/v1/settings/branding/revisions", headers=_headers(reader))
    assert allowed.status_code == 200, allowed.text

    missing = client.get(
        "/api/v1/settings/no-such-namespace-404/revisions", headers=_headers(reader)
    )
    _assert_not_found(missing, NAMESPACE_NOT_FOUND)


def test_activate_unknown_candidate_is_404(
    client, settings_setup, switch_settings_actor
):
    writer = switch_settings_actor(settings_setup["writer"])
    candidate = _create(
        client, writer, key="system_name", value="404 激活对照", version=1
    )

    missing = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": 999},
        headers=_headers(writer, version=1),
    )
    _assert_not_found(missing, CANDIDATE_NOT_FOUND)

    _validate(client, writer, candidate)
    activated = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": candidate},
        headers=_headers(writer, version=1),
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["data"]["active_revision"] == candidate


def test_rollback_unknown_target_is_404(client, settings_setup, switch_settings_actor):
    writer = switch_settings_actor(settings_setup["writer"])
    candidate = _create(
        client, writer, key="system_name", value="404 回滚对照", version=1
    )
    _validate(client, writer, candidate)
    activated = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": candidate},
        headers=_headers(writer, version=1),
    )
    assert activated.status_code == 200, activated.text
    head_version = activated.json()["data"]["version"]

    missing = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": 999},
        headers=_headers(
            writer, version=head_version, key=f"nf-rb-{uuid.uuid4().hex[:12]}"
        ),
    )
    _assert_not_found(missing, CANDIDATE_NOT_FOUND)

    rolled = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": 1},
        headers=_headers(
            writer, version=head_version, key=f"nf-rb-{uuid.uuid4().hex[:12]}"
        ),
    )
    assert rolled.status_code == 201, rolled.text
