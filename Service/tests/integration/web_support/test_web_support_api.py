"""F07.01-A web-support management API acceptance."""

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def test_web_support_requires_session_and_read_permission(client, web_support_setup):
    client.cookies.clear()
    assert client.get("/api/v1/visitor-conversations").status_code == 401

    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    listed = client.get("/api/v1/visitor-conversations", headers=ORIGIN)
    denied = client.post(
        f"/api/v1/visitor-conversations/{web_support_setup['conversations'][0]}/claim",
        headers=_headers(reader["csrf"], version=1),
    )
    assert listed.status_code == 200
    assert len(listed.json()["data"]) == 2
    assert denied.status_code == 403


def test_web_support_list_detail_and_tenant_isolation(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    listed = client.get(
        "/api/v1/visitor-conversations?status=open&limit=1",
        headers=ORIGIN,
    )
    assert listed.status_code == 200
    assert listed.json()["page"]["next_cursor"]
    detail = client.get(
        f"/api/v1/visitor-conversations/{web_support_setup['conversations'][0]}",
        headers=ORIGIN,
    )
    cross = client.get(
        f"/api/v1/visitor-conversations/{web_support_setup['other_conversation']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.headers["etag"] == '"1"'
    assert detail.json()["data"]["unread_count"] == 1
    assert cross.status_code == 404
    assert actor["member_id"]


def test_claim_is_cas_and_transfer_wait_resolve_close(client, web_support_setup):
    conversation_id = web_support_setup["conversations"][0]
    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claim = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claim.status_code == 200
    assert claim.json()["data"]["status"] == "assigned"
    assert claim.json()["data"]["assignee_id"] == member_a["member_id"]
    assert claim.json()["data"]["unread_count"] == 1
    assert claim.json()["data"]["my_read_seq"] == 0

    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])
    stale = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_b["csrf"], version=1),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    transfer = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/transfer",
        json={"membership_id": member_b["member_id"]},
        headers=_headers(member_a["csrf"], version=2),
    )
    assert transfer.status_code == 200
    assert transfer.json()["data"]["assignee_id"] == member_b["member_id"]

    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])
    waiting = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/wait",
        headers=_headers(member_b["csrf"], version=3),
    )
    resolved = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/resolve",
        headers=_headers(member_b["csrf"], version=4),
    )
    closed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/close",
        headers=_headers(member_b["csrf"], version=5),
    )
    assert waiting.json()["data"]["status"] == "waiting"
    assert resolved.json()["data"]["status"] == "resolved"
    assert closed.json()["data"]["status"] == "closed"
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/wait",
        headers=_headers(member_b["csrf"], version=6),
    )
    transfer_closed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/transfer",
        json={"membership_id": member_a["member_id"]},
        headers=_headers(member_b["csrf"], version=6),
    )
    assert denied.status_code == 409
    assert transfer_closed.status_code == 409


def test_message_idempotency_read_and_hide_are_member_independent(
    client,
    web_support_setup,
):
    conversation_id = web_support_setup["conversations"][0]
    message_id = web_support_setup["messages"][0]
    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claim = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claim.status_code == 200

    client_id = "11111111-1111-4111-8111-111111111111"
    payload = {"client_message_id": client_id, "text": "您好，请讲。"}
    first = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        json=payload,
        headers=_headers(member_a["csrf"]),
    )
    replay = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        json=payload,
        headers=_headers(member_a["csrf"]),
    )
    conflict = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        json={"client_message_id": client_id, "text": "不同正文"},
        headers=_headers(member_a["csrf"]),
    )
    assert (first.status_code, replay.status_code, conflict.status_code) == (
        201,
        200,
        409,
    )
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]

    read = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/read",
        json={"message_id": message_id},
        headers=_headers(member_a["csrf"]),
    )
    hidden = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/hide-before",
        json={"message_id": message_id},
        headers=_headers(member_a["csrf"]),
    )
    a_messages = client.get(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        headers=ORIGIN,
    )
    assert read.json()["data"]["unread_count"] == 0
    assert hidden.status_code == 204
    assert [row["seq"] for row in a_messages.json()["data"]] == [2]

    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])
    b_detail = client.get(
        f"/api/v1/visitor-conversations/{conversation_id}",
        headers=ORIGIN,
    )
    b_messages = client.get(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        headers=ORIGIN,
    )
    assert b_detail.json()["data"]["unread_count"] == 1
    assert b_detail.json()["data"]["my_read_seq"] == 0
    assert [row["seq"] for row in b_messages.json()["data"]] == [1, 2]
    assert member_b["member_id"]


def test_claim_without_if_match_is_428_not_state_conflict(client, web_support_setup):
    """缺 If-Match 必须在版本检查处返回 428，不能被 409 状态守卫抢先。

    service.claim_conversation 里 _expect_version 在 status != "open" 之前，
    所以「已接手 + 缺头」必须是 428；若有人把两个守卫对调，这条会变成 409。
    """

    conversation_id = web_support_setup["conversations"][0]
    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["data"]["status"] == "assigned"

    missing = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"]),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=2),
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 409, with_version.text
    assert with_version.json()["error"]["code"] == "STATE_CONFLICT"


def test_transfer_without_if_match_is_428_not_state_conflict(client, web_support_setup):
    """缺 If-Match 必须在版本检查处返回 428，不能被「不是负责人」的 409 抢先。

    service.transfer_conversation 里 _expect_version 在 _expect_assignee 与
    status 守卫之前；若有人把顺序对调，这条会静默变成 409。
    """

    conversation_id = web_support_setup["conversations"][0]
    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["data"]["assignee_id"] == member_a["member_id"]

    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])
    url = f"/api/v1/visitor-conversations/{conversation_id}/transfer"
    body = {"membership_id": member_a["member_id"]}

    missing = client.post(url, json=body, headers=_headers(member_b["csrf"]))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.post(url, json=body, headers=_headers(member_b["csrf"], version=2))
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 409, with_version.text
    assert with_version.json()["error"]["code"] == "STATE_CONFLICT"

    headers = [*_headers(member_b["csrf"]).items(), ("If-Match", '"2"'), ("If-Match", '"3"')]
    multiple = client.post(url, json=body, headers=headers)
    assert multiple.status_code == 400, multiple.text
    assert multiple.json()["error"]["code"] == "INVALID_REQUEST"


def _claim_for_transition(client, web_support_setup) -> tuple[str, dict]:
    """认领会话，返回 (conversation_id, 负责人 actor)，版本停在 2 / assigned。"""

    conversation_id = web_support_setup["conversations"][0]
    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["data"]["version"] == 2
    return conversation_id, member_a


def test_wait_without_if_match_is_428_not_assignee_conflict(
    client,
    web_support_setup,
):
    """缺 If-Match 必须在 _transition 的版本检查处返回 428，不能变成 409。

    api.py 的 _transition 在 :116 调 _if_match_version(request)，进入
    service.transition_conversation 之前就完成版本检查；service 里
    _expect_version 也在 _expect_assignee 与状态守卫之前。所以「非负责人 +
    缺 If-Match」必须是 428；若有人把版本检查挪到负责人校验之后，这条会
    静默变成 409 STATE_CONFLICT。
    """

    conversation_id, member_a = _claim_for_transition(client, web_support_setup)
    url = f"/api/v1/visitor-conversations/{conversation_id}/wait"
    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])

    missing = client.post(url, headers=_headers(member_b["csrf"]))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.post(url, headers=_headers(member_b["csrf"], version=2))
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 409, with_version.text
    assert with_version.json()["error"]["code"] == "STATE_CONFLICT"

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    done = client.post(url, headers=_headers(member_a["csrf"], version=2))
    assert done.status_code == 200, done.text
    assert done.json()["data"]["status"] == "waiting"
    assert done.json()["data"]["version"] == 3


def test_resolve_without_if_match_is_428_not_assignee_conflict(
    client,
    web_support_setup,
):
    """缺 If-Match 必须在 _transition 的版本检查处返回 428，不能变成 409。

    api.py 的 _transition 在 :116 调 _if_match_version(request)，进入
    service.transition_conversation 之前就完成版本检查；service 里
    _expect_version 也在 _expect_assignee 与状态守卫之前。所以「非负责人 +
    缺 If-Match」必须是 428；若有人把版本检查挪到负责人校验之后，这条会
    静默变成 409 STATE_CONFLICT。
    """

    conversation_id, member_a = _claim_for_transition(client, web_support_setup)
    url = f"/api/v1/visitor-conversations/{conversation_id}/resolve"
    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])

    missing = client.post(url, headers=_headers(member_b["csrf"]))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.post(url, headers=_headers(member_b["csrf"], version=2))
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 409, with_version.text
    assert with_version.json()["error"]["code"] == "STATE_CONFLICT"

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    done = client.post(url, headers=_headers(member_a["csrf"], version=2))
    assert done.status_code == 200, done.text
    assert done.json()["data"]["status"] == "resolved"
    assert done.json()["data"]["version"] == 3


def test_close_without_if_match_is_428_not_assignee_conflict(
    client,
    web_support_setup,
):
    """缺 If-Match 必须在 _transition 的版本检查处返回 428，不能变成 409。

    api.py 的 _transition 在 :116 调 _if_match_version(request)，进入
    service.transition_conversation 之前就完成版本检查；service 里
    _expect_version 也在 _expect_assignee 与状态守卫之前。所以「非负责人 +
    缺 If-Match」必须是 428；若有人把版本检查挪到负责人校验之后，这条会
    静默变成 409 STATE_CONFLICT。
    """

    conversation_id, member_a = _claim_for_transition(client, web_support_setup)
    url = f"/api/v1/visitor-conversations/{conversation_id}/close"
    member_b = web_support_setup["switch"](web_support_setup["actors"]["member_b"])

    missing = client.post(url, headers=_headers(member_b["csrf"]))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.post(url, headers=_headers(member_b["csrf"], version=2))
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 409, with_version.text
    assert with_version.json()["error"]["code"] == "STATE_CONFLICT"

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    done = client.post(url, headers=_headers(member_a["csrf"], version=2))
    assert done.status_code == 200, done.text
    assert done.json()["data"]["status"] == "closed"
    assert done.json()["data"]["version"] == 3
