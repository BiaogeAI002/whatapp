"""F11 活动 —— 404 两格：未知 id 的 PATCH 与 validate。

出口层级（L2 资源取行）：
  * `service.patch_campaign` 先按 `(tenant_id, id)` 取行，`row is None` → 404「活动不存在」；
  * `service.validate_campaign` 同样先取行再判版本，`row is None` → 404「活动不存在」。

门清单（7.4，负向请求逐道绕开）：
  1. `dependencies=[Depends(M_SESSION)]` → 缺会话 401；本用例带完整会话。
  2. handler 首句 `_member_context(request, "campaigns.edit", mutation=True)` → 缺权限 403，
     且 mutation=True 时在权限码之前先校验 Origin/CSRF；本用例带正确 Origin 与 X-CSRF-Token。
  3. `_if_match_version(request)` → 缺 If-Match 428、非法 If-Match 400；
     本用例带合法 `If-Match: "1"`。
  4. `validate` 额外要求 `Idempotency-Key`（16–128 字符）；本用例按合法长度构造。
  5. 取行之后的 `status != draft` / `version != expected` 都是 409，与 404 无关——所以必须用
     不存在但形状合法的 UUID 才能测到 L2 这道出口。

两个用例都带正向对照（同 actor、同请求头，目标换成真实活动），确保 404 来自取行而不是别的门。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, key: str | None = None, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        value["Idempotency-Key"] = key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _campaign_body(setup: dict) -> dict:
    return {
        "name": "404 取行样板活动",
        "connection_id": setup["connection_id"],
        "message_template_id": setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }


def _create_campaign(client, actor: dict, setup: dict) -> dict:
    response = client.post(
        "/api/v1/campaigns",
        json=_campaign_body(setup),
        headers=_headers(actor, key=f"campaign-404-{uuid.uuid4().hex[:12]}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_patch_unknown_campaign_returns_not_found(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    unknown = uuid.uuid4()

    response = client.patch(
        f"/api/v1/campaigns/{unknown}",
        json={"name": "不存在的活动"},
        headers=_headers(editor, version=1),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "活动不存在", payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一 actor、同一套请求头，目标换成真实活动 → 200。
    campaign = _create_campaign(client, editor, campaign_setup)
    allowed = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"name": "404 对照改名"},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_validate_unknown_campaign_returns_not_found(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    unknown = uuid.uuid4()

    response = client.post(
        f"/api/v1/campaigns/{unknown}/validate",
        headers=_headers(
            editor,
            key=f"campaign-404-{uuid.uuid4().hex[:12]}",
            version=1,
        ),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "活动不存在", payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：真实活动 + 同一套请求头 → 202（新建验证任务）。
    campaign = _create_campaign(client, editor, campaign_setup)
    allowed = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key=f"campaign-404-{uuid.uuid4().hex[:12]}",
            version=campaign["version"],
        ),
    )
    assert allowed.status_code == 202, allowed.text
