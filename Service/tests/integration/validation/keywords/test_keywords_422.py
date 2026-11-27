"""422 负向覆盖：keyword-rules 4 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET    /keyword-rules        ?limit=101   query limit ge=1,le=100   api.py:69
    POST   /keyword-rules        body 缺 phrase  CreateKeywordRuleRequest  api.py:129
    GET    /keyword-rules/{id}   id 非 UUID   path id: UUID            api.py:93
    DELETE /keyword-rules/{id}   id 非 UUID   path id: UUID            api.py:207

权限门写在 handler 内（`keywords/api.py:39-52` 的 `_member_context`），所以校验
阶段先于权限/CSRF/If-Match：DELETE 即使缺 If-Match 也先得 422。每格带正向对照，
同 op 合法输入拿 200/201/204。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create_rule(client, actor: dict, *, key: str) -> dict:
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "422 预算", "mode": "contains", "enabled": True},
        headers={**_headers(actor["csrf"]), "Idempotency-Key": key},
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _login(client, setup, name: str) -> dict:
    return setup["switch"](setup["actors"][name])


def test_keyword_rule_list_rejects_out_of_range_limit(client, keyword_setup):
    _login(client, keyword_setup, "reader")

    denied = client.get("/api/v1/keyword-rules", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/keyword-rules", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_keyword_rule_create_rejects_missing_phrase(client, keyword_setup):
    actor = _login(client, keyword_setup, "writer")

    denied = client.post(
        "/api/v1/keyword-rules",
        json={"mode": "contains"},
        headers={**_headers(actor["csrf"]), "Idempotency-Key": "kw422-create-denied-0001"},
    )
    _assert_validation(denied, "phrase")

    allowed = _create_rule(client, actor, key="kw422-create-0001")
    assert allowed["phrase"] == "422 预算"


def test_keyword_rule_detail_rejects_malformed_id(client, keyword_setup):
    actor = _login(client, keyword_setup, "writer")
    rule = _create_rule(client, actor, key="kw422-create-0002")

    denied = client.get("/api/v1/keyword-rules/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/keyword-rules/{rule['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_keyword_rule_delete_rejects_malformed_id(client, keyword_setup):
    actor = _login(client, keyword_setup, "writer")
    rule = _create_rule(client, actor, key="kw422-create-0003")

    denied = client.delete("/api/v1/keyword-rules/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/keyword-rules/{rule['id']}",
        headers=_headers(actor["csrf"], **{"If-Match": f'"{rule["version"]}"'}),
    )
    assert allowed.status_code == 204, allowed.text
