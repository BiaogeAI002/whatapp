"""404 资源不存在：settings 三格（v8 口径）。

用例对象来自扫描器 `404.missing`（main 9899fc9，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/settings/{param}                      （未知命名空间）
    GET  /api/v1/settings/{param}/revisions/{param}    （不存在的候选版本）
    POST /api/v1/settings/{param}/validate             （校验不存在的候选版本）

判据：有效会话 + 该 op 权限 + 合法 CSRF/If-Match/Idempotency-Key/body，
**只让资源不存在** → 404；无 `data`、`details is None`。

404 出处：
* 未知命名空间 → `settings/registry.py:132`（`namespace_spec`）；
* 不存在的候选版本 → `settings/service.py:110`（`_revision`）：
  - GET revision 直接走 `get_revision`；
  - validate 先 `_require_head`（head 存在）再 `_revision`，所以版本不存在才 404。

`_context` 的链序是 `_actor` → `_require_permission` → CSRF →（mutation 且
permission 属 `ADMIN_PERMISSIONS` 时）`require_mfa_verified`；本文件写操作 actor
走真实 MFA 流程，读操作只用 `settings.read` 会话。

写法约束：URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None, key: str | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    if key is not None:
        value["Idempotency-Key"] = key
    return value


def _assert_not_found(response, message: str) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == message, payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_unknown_namespace_is_404(client, settings_setup, switch_settings_actor):
    reader = switch_settings_actor(settings_setup["reader"])

    allowed = client.get(
        "/api/v1/settings/branding",
        headers=_headers(reader),
    )
    assert allowed.status_code == 200, allowed.text

    missing = client.get(
        "/api/v1/settings/qa2-unknown-namespace",
        headers=_headers(reader),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing, "配置命名空间不存在")


def test_absent_revision_is_404(client, settings_setup, switch_settings_actor):
    reader = switch_settings_actor(settings_setup["reader"])

    allowed = client.get(
        "/api/v1/settings/branding/revisions/1",
        headers=_headers(reader),
    )
    assert allowed.status_code == 200, allowed.text

    missing = client.get(
        "/api/v1/settings/branding/revisions/999999",
        headers=_headers(reader),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing, "配置候选不存在")


def test_validate_absent_revision_is_404(client, settings_setup, switch_settings_actor):
    writer = switch_settings_actor(settings_setup["writer"])

    created = client.put(
        "/api/v1/settings/branding/system_name",
        json={"value": "QA2 404 品牌"},
        headers=_headers(
            writer,
            version=1,
            key=f"nf-setting-{uuid.uuid4().hex[:12]}",
        ),
    )
    assert created.status_code == 201, created.text
    candidate_version = created.json()["data"]["candidate_version"]

    validated = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": candidate_version},
        headers=_headers(writer, key=f"nf-validate-{uuid.uuid4().hex[:12]}"),
    )
    assert validated.status_code == 202, validated.text

    missing = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": 999999},
        headers=_headers(writer, key=f"nf-validate-{uuid.uuid4().hex[:12]}"),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing, "配置候选不存在")
