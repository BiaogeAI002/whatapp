"""403 负向覆盖：api-keys 两格（DELETE 撤销 / POST rotate）的权限门。

403 出处：`developer/api.py` 两个 handler 第一句都是
`_guard(request, <code>, mutation=True)`，而 `_guard` 的第一句是
`_require_permission(actor, permission)`（`identity/api.py:175-179`）：
缺码即 `FORBIDDEN` + `"权限不足"` + 403，且判定先于 Origin/CSRF/If-Match/Idempotency
与资源查找——所以「无权者」拿不到门后任何语义。

负向构造用的是同一租户、同一把**真实签发出来**的 key、同一路径，只把 actor 换成
缺该权限码的成员：这样 403 只可能来自权限门，排除了「资源不存在」(404)、
「参数形状」(422)、「版本/幂等头缺失」(428/400) 的替代解释。
正向对照：同租户换回带完整 `API_KEY_PERMISSIONS` 的 actor，对同一把 key
执行同一请求 → 204 / 200，证明请求本身是可成功的。

注：本文件的 403 断言校验 `message == "权限不足"`——**依赖用户可见文案，改文案时同步改这里**。
"""

import uuid
from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}
DENIED_MESSAGE = "权限不足"
REVOKE = "api_keys.revoke"
ROTATE = "api_keys.rotate"


def _headers(
    csrf: str,
    *,
    if_match: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, str]:
    value = {**ORIGIN, "X-CSRF-Token": csrf}
    if if_match is not None:
        value["If-Match"] = if_match
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    return value


def _issue_key(client, actor: dict, connections: list[dict]) -> tuple[str, str]:
    """签一把真实 key：负向与正向对照都用它，避免「不存在」抢在权限门前。

    返回 (key_id, prefix)：prefix 是 rotate 独有的可观测信号——`revoke` 只会
    让 version 自增，`version == 2` 单看不能证明「轮换过」。
    """
    body = {
        "name": f"403 perm key {uuid.uuid4().hex[:8]}",
        "scopes": ["connections.read"],
        "resource_scope": {"connection_ids": [row["id"] for row in connections]},
        "expires_at": (datetime.now(UTC) + timedelta(days=1))
        .isoformat()
        .replace("+00:00", "Z"),
    }
    created = client.post(
        "/api/v1/api-keys",
        json=body,
        headers=_headers(actor["csrf"], idempotency_key=f"perm-key-{uuid.uuid4().hex[:12]}"),
    )
    assert created.status_code == 201, created.text
    key = created.json()["data"]["key"]
    return key["id"], key["prefix"]


def _assert_permission_denied(response) -> None:
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    assert error["message"] == DENIED_MESSAGE, error
    assert error["details"] is None, error


def test_revoke_api_key_requires_revoke_permission(
    client, developer_operator, make_developer_connections
):
    owner = developer_operator()
    connections = make_developer_connections(owner["tenant"]["id"], count=1)
    key_id, _prefix = _issue_key(client, owner, connections)

    # 同租户、缺 api_keys.revoke：CSRF 合法、key 真实存在，只差这一个码
    limited = developer_operator(
        tenant=owner["tenant"], codes=("api_keys.read", "api_keys.create")
    )
    denied = client.delete(f"/api/v1/api-keys/{key_id}", headers=_headers(limited["csrf"]))
    _assert_permission_denied(denied)

    # 反证：同租户换回完整权限 actor，删同一把 key → 204
    allowed_actor = developer_operator(tenant=owner["tenant"])
    allowed = client.delete(
        f"/api/v1/api-keys/{key_id}", headers=_headers(allowed_actor["csrf"])
    )
    assert allowed.status_code == 204, allowed.text


def test_rotate_api_key_requires_rotate_permission(
    client, developer_operator, make_developer_connections
):
    owner = developer_operator()
    connections = make_developer_connections(owner["tenant"]["id"], count=1)
    key_id, created_prefix = _issue_key(client, owner, connections)

    limited = developer_operator(
        tenant=owner["tenant"], codes=("api_keys.read", "api_keys.create", "api_keys.revoke")
    )
    denied = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=_headers(
            limited["csrf"],
            if_match='"1"',
            idempotency_key=f"perm-rotate-{uuid.uuid4().hex[:12]}",
        ),
    )
    _assert_permission_denied(denied)

    # 反证：完整权限 actor 对同一把 key 轮换 → 200，且换了新 key
    allowed_actor = developer_operator(tenant=owner["tenant"])
    allowed = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=_headers(
            allowed_actor["csrf"],
            if_match='"1"',
            idempotency_key=f"perm-rotate-ok-{uuid.uuid4().hex[:12]}",
        ),
    )
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()["data"]
    rotated = body["key"]
    # 轮换保留 key 身份、换 prefix/secret 并 version +1（`developer/service.py:313-316`）。
    # 单看 version==2 不够：`revoke` 同样自增，所以必须断言 rotate 独有的 prefix 换新，
    # 以及明文 secret 只在轮换响应里下发（secret_available=true）。
    assert rotated["id"] == key_id
    assert rotated["version"] == 2
    assert rotated["prefix"] != created_prefix
    assert body["secret_available"] is True
