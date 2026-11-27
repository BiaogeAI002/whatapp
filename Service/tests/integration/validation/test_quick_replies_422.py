"""422 = 请求形状被校验，不等于业务规则（NEGATIVE-COVERAGE-STATUS-CRITERIA §2.6）。

判据：合法会话 + 合法权限 + 非法形状 -> 422 且 error.code == VALIDATION_FAILED。
覆盖 lock 里 quick-replies 的两格 422：GET /quick-replies、POST /quick-replies。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, key: str = "validation-422-quick-replies") -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"], "Idempotency-Key": key}


def _assert_validation_failed(response, field: str) -> None:
    assert response.status_code == 422, response.text
    payload = response.json()
    assert payload["error"]["code"] == "VALIDATION_FAILED", payload
    assert field in str(payload["error"].get("details")), payload


def test_list_quick_replies_rejects_out_of_range_limit(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["reader_a"])
    for limit in (0, 101):
        response = client.get(
            f"/api/v1/quick-replies?limit={limit}",
            headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
        )
        _assert_validation_failed(response, "limit")


def test_create_quick_reply_rejects_missing_body_field(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/quick-replies",
        json={"title": "缺正文"},
        headers=_headers(actor),
    )
    _assert_validation_failed(response, "body")


def test_create_quick_reply_rejects_unknown_field(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/quick-replies",
        json={"title": "多余字段", "body": "正文", "unexpected": 1},
        headers=_headers(actor, key="validation-422-quick-replies-extra"),
    )
    _assert_validation_failed(response, "unexpected")
