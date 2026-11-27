"""403 负向覆盖：dictionaries 2 格 —— 有效会话 + 缺权限必拒。

    格                         handler → 权限门                            来源
    GET   /dictionaries/{id}   api.py:94  → _member_context :45  dictionaries.read    perm
    PATCH /dictionaries/{id}   api.py:173 → _member_context :45  dictionaries.write   perm

`_member_context`（`dictionaries/api.py:38-52`）：`_actor`（无会话 → 401）→
`_require_permission`（`identity/api.py:178-179` raise FORBIDDEN/403）→ 仅
mutation 才 `check_csrf`；权限判定在 CSRF/If-Match/查找之前。
PATCH 负向带该会话自己的正确 CSRF 与正确 If-Match，只让权限码一项缺失。
正向反证：GET 换 `reader`（仅读码）拿 200，PATCH 换 `writer` 拿 200。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _create(client, actor: dict, *, key: str) -> dict:
    response = client.post(
        "/api/v1/dictionaries",
        json={
            "category": "contact_source",
            "code": "offline_event_403",
            "label": "线下活动",
            "enabled": True,
        },
        headers={**_headers(actor["csrf"]), "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_dictionary_detail_forbidden_without_read_permission(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    value = _create(
        client,
        switch_dictionary_actor(dictionary_setup["actors"]["writer"]),
        key="d403-create-detail",
    )

    switch_dictionary_actor(dictionary_setup["actors"]["no_permission"])
    denied = client.get(f"/api/v1/dictionaries/{value['id']}", headers=ORIGIN)
    _assert_forbidden(denied)

    switch_dictionary_actor(dictionary_setup["actors"]["reader"])
    allowed = client.get(f"/api/v1/dictionaries/{value['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_dictionary_patch_forbidden_without_write_permission(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    value = _create(
        client,
        switch_dictionary_actor(dictionary_setup["actors"]["writer"]),
        key="d403-create-patch",
    )

    denied_actor = switch_dictionary_actor(dictionary_setup["actors"]["no_permission"])
    denied = client.patch(
        f"/api/v1/dictionaries/{value['id']}",
        json={"label": "改标签"},
        headers=_headers(denied_actor["csrf"], version=value["version"]),
    )
    _assert_forbidden(denied)

    allowed_actor = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    allowed = client.patch(
        f"/api/v1/dictionaries/{value['id']}",
        json={"label": "改标签"},
        headers=_headers(allowed_actor["csrf"], version=value["version"]),
    )
    assert allowed.status_code == 200, allowed.text
