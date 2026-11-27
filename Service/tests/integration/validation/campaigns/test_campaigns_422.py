"""422 负向覆盖：campaigns 6 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET   /campaigns                          ?limit=101    query limit        api.py:61
    GET   /campaigns/{id}                     id 非 UUID    path               api.py:83
    PATCH /campaigns/{id}                     id 非 UUID    path               api.py:166
    POST  /campaigns/{id}/validate            id 非 UUID    path               api.py:220
    GET   /campaigns/{c}/validations/{v}      c 非 UUID    path campaign_id   api.py:244
    GET   /campaigns/{id}/recipient-previews  ?limit=101    query limit        api.py:266

六格的 422 都在进入 handler 之前。正向对照：列表与详情 200，其余落门后业务码
（活动刚创建处于 validating，PATCH 409 / validate 202 / 校验详情 404）。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"], **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create_campaign(client, setup) -> str:
    editor = setup["switch"](setup["editor"])
    created = client.post(
        "/api/v1/campaigns",
        json={
            "name": "422 campaign",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {
                    "source": "recipient.display_name",
                    "fallback": "customer",
                }
            },
            "recipient_filter": {"tags": ["vip", "lead"]},
        },
        headers=_headers(editor, **{"Idempotency-Key": f"camp422-create-{uuid.uuid4().hex}"}),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]["id"]


def test_campaign_list_rejects_out_of_range_limit(client, campaign_setup):
    campaign_setup["switch"](campaign_setup["reader"])

    denied = client.get("/api/v1/campaigns", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/campaigns", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_campaign_detail_rejects_malformed_id(client, campaign_setup):
    campaign_id = _create_campaign(client, campaign_setup)
    campaign_setup["switch"](campaign_setup["reader"])

    denied = client.get("/api/v1/campaigns/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/campaigns/{campaign_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_campaign_patch_rejects_malformed_id(client, campaign_setup):
    campaign_id = _create_campaign(client, campaign_setup)
    editor = campaign_setup["switch"](campaign_setup["editor"])

    denied = client.patch(
        "/api/v1/campaigns/not-a-uuid",
        json={"name": "改名"},
        headers=_headers(editor),
    )
    _assert_validation(denied, "id")

    detail = client.get(f"/api/v1/campaigns/{campaign_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    version = detail.json()["data"]["version"]
    allowed = client.patch(
        f"/api/v1/campaigns/{campaign_id}",
        json={"name": "改名"},
        headers=_headers(editor, **{"If-Match": f'"{version}"'}),
    )
    assert allowed.status_code == 200, allowed.text


def test_campaign_validate_rejects_malformed_id(client, campaign_setup):
    campaign_id = _create_campaign(client, campaign_setup)
    editor = campaign_setup["switch"](campaign_setup["editor"])

    denied = client.post("/api/v1/campaigns/not-a-uuid/validate", headers=_headers(editor))
    _assert_validation(denied, "id")

    detail = client.get(f"/api/v1/campaigns/{campaign_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    version = detail.json()["data"]["version"]
    allowed = client.post(
        f"/api/v1/campaigns/{campaign_id}/validate",
        headers=_headers(
            editor,
            **{"If-Match": f'"{version}"', "Idempotency-Key": "camp422-validate-0001"},
        ),
    )
    assert allowed.status_code == 202, allowed.text


def test_campaign_validation_detail_rejects_malformed_id(client, campaign_setup):
    campaign_id = _create_campaign(client, campaign_setup)
    campaign_setup["switch"](campaign_setup["reader"])

    denied = client.get(
        "/api/v1/campaigns/not-a-uuid/validations/not-a-uuid",
        headers=ORIGIN,
    )
    _assert_validation(denied, "campaign_id")

    allowed = client.get(
        f"/api/v1/campaigns/{campaign_id}/validations/{uuid.uuid4()}",
        headers=ORIGIN,
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_campaign_recipient_previews_rejects_out_of_range_limit(
    client,
    campaign_setup,
):
    campaign_id = _create_campaign(client, campaign_setup)
    campaign_setup["switch"](campaign_setup["editor"])

    denied = client.get(
        f"/api/v1/campaigns/{campaign_id}/recipient-previews",
        params={"limit": 101},
        headers=ORIGIN,
    )
    _assert_validation(denied, "limit")

    allowed = client.get(
        f"/api/v1/campaigns/{campaign_id}/recipient-previews",
        params={"limit": 1},
        headers=ORIGIN,
    )
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"
