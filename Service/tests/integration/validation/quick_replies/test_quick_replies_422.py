"""422 负向覆盖：quick-replies 2 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET    /quick-replies/{id}   id 非 UUID   path id: UUID   api.py:107
    DELETE /quick-replies/{id}   id 非 UUID   path id: UUID   api.py:232

path 参数校验在 handler 之前，所以 DELETE 即使缺 If-Match 也先得 422
（If-Match 是 handler 内的版本检查，见 quick_replies/api.py:232 之后）。
负向带有效会话，正向对照同 op 拿 200 / 204。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"], **extra}


def _create(client, actor: dict, *, key: str) -> dict:
    created = client.post(
        "/api/v1/quick-replies",
        json={"title": "422 快捷回复", "body": "您好，我们是客服。"},
        headers={**_headers(actor), "Idempotency-Key": key},
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_quick_reply_detail_rejects_malformed_id(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    reply = _create(client, actor, key="qr422-create-0001")

    denied = client.get("/api/v1/quick-replies/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/quick-replies/{reply['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_quick_reply_delete_rejects_malformed_id(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    reply = _create(client, actor, key="qr422-create-0002")

    denied = client.delete("/api/v1/quick-replies/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/quick-replies/{reply['id']}",
        headers=_headers(actor, **{"If-Match": f'"{reply["version"]}"'}),
    )
    assert allowed.status_code == 204, allowed.text
