"""403 权限不足必拒：quick-replies detail 三操作（扫描器修后仍缺的真实缺口）。

用例表来自只读扫描器，不是手抄：

    TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py --json
    → 403.missing 中 /api/v1/quick-replies/{param} 三条：GET / PATCH / DELETE
    （main 2448147；这三条不在「直接调用写法漏统计」的 17 条盲区里，
     修掉那处扫描器 bug 后依然是缺口，所以不是重复用例）

判据（每条都带正向对照，证明 403 来自「权限不足」而不是「资源不存在/路径错」）：
1. 无权限 actor 访问**合法的、库里不存在的 UUID** → 403；
2. 同一个 path 换**有对应权限**的 actor → 404（若守卫退化成"先查资源"，
   第 1 步会变成 404、第 2 步仍是 404，两条一红一绿才说明权限判定在前）；
3. 错误体 code == "FORBIDDEN"，无 data 键、details 为 None（不泄漏资源内容）。

写法约束同 401 样板：响应先赋值给变量、status_code 断言写在用例体内，
否则扫描器按数据流绑不回来（直接调用与 helper 内断言都不会被计入）。
"""

import pytest

ORIGIN = {"Origin": "http://testserver"}

# 合法格式、且库里不存在的 id（每个用例前 clean_tables 清空）。
ABSENT_REPLY_IDS = [
    "00000000-0000-4000-8000-000000000000",
    "3f1c0f3e-9a4b-4c2d-8e7f-5a6b7c8d9e0f",
]


def _assert_forbidden(response, method: str, path: str) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


@pytest.mark.parametrize("reply_id", ABSENT_REPLY_IDS)
def test_get_detail_forbidden_without_read_permission(client, quick_reply_setup, reply_id):
    path = f"/api/v1/quick-replies/{reply_id}"
    quick_reply_setup["switch"](quick_reply_setup["actors"]["no_permission"])
    response = client.get(path, headers=ORIGIN)
    assert response.status_code == 403, ("GET", path, response.text)
    _assert_forbidden(response, "GET", path)

    quick_reply_setup["switch"](quick_reply_setup["actors"]["reader_a"])
    control = client.get(path, headers=ORIGIN)
    assert control.status_code == 404, ("control", path, control.text)


@pytest.mark.parametrize("reply_id", ABSENT_REPLY_IDS)
def test_patch_forbidden_for_read_only_actor(client, quick_reply_setup, reply_id):
    path = f"/api/v1/quick-replies/{reply_id}"
    reader = quick_reply_setup["switch"](quick_reply_setup["actors"]["reader_a"])
    response = client.patch(
        path,
        json={"title": "只读角色不得修改"},
        headers={**ORIGIN, "X-CSRF-Token": reader["csrf"], "If-Match": '"1"'},
    )
    assert response.status_code == 403, ("PATCH", path, response.text)
    _assert_forbidden(response, "PATCH", path)

    writer = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    control = client.patch(
        path,
        json={"title": "有写权限"},
        headers={**ORIGIN, "X-CSRF-Token": writer["csrf"], "If-Match": '"1"'},
    )
    assert control.status_code == 404, ("control", path, control.text)


@pytest.mark.parametrize("reply_id", ABSENT_REPLY_IDS)
def test_delete_forbidden_for_read_only_actor(client, quick_reply_setup, reply_id):
    path = f"/api/v1/quick-replies/{reply_id}"
    reader = quick_reply_setup["switch"](quick_reply_setup["actors"]["reader_a"])
    response = client.delete(
        path,
        headers={**ORIGIN, "X-CSRF-Token": reader["csrf"], "If-Match": '"1"'},
    )
    assert response.status_code == 403, ("DELETE", path, response.text)
    _assert_forbidden(response, "DELETE", path)

    writer = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    control = client.delete(
        path,
        headers={**ORIGIN, "X-CSRF-Token": writer["csrf"], "If-Match": '"1"'},
    )
    assert control.status_code == 404, ("control", path, control.text)
