"""422 负向覆盖：provider webhook 一格的路径 UUID（VALIDATION_FAILED）。

    POST /webhooks/provider/{connection_id}   connection_id=not-a-uuid
        connections/api.py:360-365（`connection_id: UUID` + 必填 `X-WA-Webhook-Token` 头）

这是 O 端点（无会话依赖）：422 完全来自请求形状——路径非 UUID，或缺 `X-WA-Webhook-Token` 头。
本用例只打路径：带一个占位 token 头，让唯一非法项是 `connection_id`，断言 details 里出现该字段。

正向对照：同端点、合法 UUID（不存在）+ 同一个头 → 过了路径校验，进到服务层
（`ingest_webhook` 先查 webhook token 配置、再按 id 取连接），落 404「连接不存在」。
token 配置用一个显式值，避免依赖部署环境里的 `evolution_webhook_token`（未配置时服务层先 503）。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
_BAD_UUID = "not-a-uuid"
_WEBHOOK_TOKEN = "validation-422-webhook-token"


def _headers() -> dict:
    return {**ORIGIN, "X-WA-Webhook-Token": _WEBHOOK_TOKEN}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_provider_webhook_rejects_non_uuid_connection_id(client):
    denied = client.post(
        f"/api/v1/webhooks/provider/{_BAD_UUID}", json={}, headers=_headers()
    )
    _assert_validation(denied, "connection_id")

    # 正向对照：合法 UUID（不存在）→ 穿过路径校验，查不到连接 → 404。
    # 服务层顺序是「token 配置 → 按 id 取连接（404）→ 校验签名」，所以这里只要把
    # token 配好、adapter 工厂换成一个占位对象即可；404 发生在使用 adapter 之前。
    client.app.state.settings.evolution_webhook_token = _WEBHOOK_TOKEN
    client.app.state.provider_adapter_factory = lambda settings: object()
    allowed = client.post(
        f"/api/v1/webhooks/provider/{uuid.uuid4()}", json={}, headers=_headers()
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text
