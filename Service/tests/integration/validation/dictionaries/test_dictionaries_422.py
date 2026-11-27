"""422 负向覆盖：dictionaries 2 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET /dictionaries          ?limit=101   query limit ge=1,le=100   api.py:71
    GET /dictionaries/{id}     id 非 UUID   path id: UUID            api.py:94

422 在进入 handler 之前由请求校验阶段产生（`app/core/errors.py:122-136`），
负向带有效会话，正向对照拿到 200，证明 422 只由该项输入非法引起。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict) -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"]}


def _create(client, actor: dict, *, key: str) -> dict:
    created = client.post(
        "/api/v1/dictionaries",
        json={
            "category": "contact_source",
            "code": "offline_422",
            "label": "线下活动",
            "enabled": True,
        },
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


def test_dictionary_list_rejects_out_of_range_limit(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    switch_dictionary_actor(dictionary_setup["actors"]["reader"])

    denied = client.get("/api/v1/dictionaries", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/dictionaries", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_dictionary_detail_rejects_malformed_id(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    value = _create(
        client,
        switch_dictionary_actor(dictionary_setup["actors"]["writer"]),
        key="d422-create-0001",
    )

    denied = client.get("/api/v1/dictionaries/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/dictionaries/{value['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
