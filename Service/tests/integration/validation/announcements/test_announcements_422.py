"""422 = 请求形状被校验（NEGATIVE-COVERAGE-STATUS-CRITERIA §2.6）。

判据：合法会话 + 合法权限 + 非法形状 -> 422 且 error.code == VALIDATION_FAILED。
覆盖 lock 里 announcements 的三格 422：GET 列表、GET 详情、DELETE 详情。
夹具来自 tests/integration/announcements/conftest.py（见本目录 conftest.py 的说明）。
"""

ORIGIN = {"Origin": "http://testserver"}


def _assert_validation_failed(response, *fields: str) -> None:
    assert response.status_code == 422, response.text
    payload = response.json()
    assert payload["error"]["code"] == "VALIDATION_FAILED", payload
    details = str(payload["error"].get("details"))
    for field in fields:
        assert field in details, (field, payload)


def test_list_announcements_rejects_out_of_range_limit(client, announcement_setup, switch_actor):
    actor = switch_actor(announcement_setup["actors"]["reader"])
    for limit in (0, 101):
        response = client.get(
            f"/api/v1/announcements?limit={limit}",
            headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
        )
        _assert_validation_failed(response, "limit")


def test_get_announcement_rejects_non_uuid_id(client, announcement_setup, switch_actor):
    actor = switch_actor(announcement_setup["actors"]["reader"])
    response = client.get(
        "/api/v1/announcements/not-a-uuid",
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
    )
    _assert_validation_failed(response, "id")


def test_stop_announcement_rejects_non_uuid_id(client, announcement_setup, switch_actor):
    actor = switch_actor(announcement_setup["actors"]["writer"])
    response = client.delete(
        "/api/v1/announcements/not-a-uuid",
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
    )
    _assert_validation_failed(response, "id")
