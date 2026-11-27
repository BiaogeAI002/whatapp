"""403 负向覆盖：files 1 格 —— 有效会话 + 缺权限必拒。

    格                    handler → 权限门                          来源
    GET /files/{id}       api.py:377 → _guard api.py:42-56        perm

`_guard`（`files/api.py:42-56`）：`_actor`（无会话 → 401）→
`_require_permission(actor, "files.read")`（`identity/api.py:178-179`
raise FORBIDDEN/403）→ 仅 mutation 才 `check_csrf`；读请求 403 只能来自权限门。
负向用 `no_permission`，正向换 `reader`（仅 `files.read`）拿真实 200。
"""

ORIGIN = {"Origin": "http://testserver"}


def test_file_detail_forbidden_without_read_permission(
    client,
    file_setup,
    ready_file_factory,
):
    file_id = ready_file_factory()

    file_setup["switch"]("no_permission")
    denied = client.get(f"/api/v1/files/{file_id}", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    file_setup["switch"]("reader")
    allowed = client.get(f"/api/v1/files/{file_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
