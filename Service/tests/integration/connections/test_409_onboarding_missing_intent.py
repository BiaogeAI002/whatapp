"""409 负向：`POST /api/v1/connections/{id}/onboarding` —— 已激活连接缺少接入意图记录。

触发点（服务层，唯一 409 出处）：

    Service/app/modules/connections/service.py:1121-1123
        if connection.status == "active":
            if intent is None:
                raise ServiceError(STATE_CONFLICT, "连接缺少接入意图记录", status_code=409)
            return _onboarding_view(intent, None, "active"), False

先决条件都在 409 之前：M 会话、`connections.create`（mutation）+ CSRF、`evolution_webhook_token`
已配置（否则 503）；连接不存在先撞 404（`:1113-1114`）。所以本文件只让「active 且无 intent」成立。

构造方式：连接用 `helpers.setup_connection` 建成 pending，然后**直接**把状态置 active
（绕过 `_transition`，因此不会写下 onboarding_intents 行）——这正是该 409 描述的那类数据状态。

写法约束：每格配一条正控（pending 连接 → 201 建意图，再调一次 → 200 复用），
证明 409 来自 intent 缺失而不是身份/权限/路由。
"""

import uuid

from helpers import FakeAdapter, headers, setup_connection
from sqlalchemy import text

CODES = (
    "connections.read",
    "connections.create",
    "connections.update",
    "connections.revoke",
)


def _fake_setup(client, seed_operator):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    return tenant, csrf, connection_id


def _start_onboarding(client, csrf: str, connection_id: str):
    return client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=headers(csrf, f"ob-{uuid.uuid4().hex[:12]}"),
    )


def test_onboarding_for_active_connection_without_intent_is_409(
    client,
    seed_operator,
    db_engine,
):
    _, csrf, connection_id = _fake_setup(client, seed_operator)
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE business_connections SET status = 'active' "
                "WHERE id = UNHEX(REPLACE(:connection_id, '-', ''))"
            ),
            {"connection_id": connection_id},
        )

    response = _start_onboarding(client, csrf, connection_id)

    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["error"]["code"] == "STATE_CONFLICT", payload
    assert payload["error"]["message"] == "连接缺少接入意图记录", payload
    assert payload["error"]["details"] is None, payload
    assert "data" not in payload, payload


def test_onboarding_for_pending_connection_creates_then_reuses_positive_control(
    client,
    seed_operator,
):
    _, csrf, connection_id = _fake_setup(client, seed_operator)

    created = _start_onboarding(client, csrf, connection_id)
    assert created.status_code == 201, created.text
    intent_id = created.json()["data"]["intent_id"]

    reused = _start_onboarding(client, csrf, connection_id)
    assert reused.status_code == 200, reused.text
    assert reused.json()["data"]["intent_id"] == intent_id
