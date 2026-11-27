"""403 权限不足必拒：announcements 详情读取（v6 口径下的 403 缺口之一）。

用例表来自只读扫描器（脚本 sha256
``7e2fc22f83234f90949434051a875ab140dcd39a34a9f5d764b74abc0d0f3fbe``，
基准 main ``31810cc``）：

    TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py --json
    → 403.missing 里 ``/api/v1/announcements/{param}`` 有 GET / PATCH / DELETE 三格；
      POST /api/v1/announcements 的 403 已由既有用例覆盖
      （``test_announcements_api.py:77`` denied_create），不在缺口里。

判据（与 quick-replies 403 样板同口径，三条缺一不可）：
1. 无权限 actor 访问**合法但库里不存在**的 UUID → 403，证明权限判定先于资源查找；
2. 同一 path 换**有 read 权限**的 actor → 404（正向对照：排除路径写错、
   以及"权限判定被挪到资源查找之后"这两种假 403）；
3. 错误体 code == "FORBIDDEN"、无 data 键、details 为 None，未认证不足时不得泄漏资源内容。

写法约束（扫描器按数据流绑定 op，两条都被实测卡过）：
- 响应先赋值给变量再断言，``client.get(...).status_code`` 直接调用不会被计入；
- ``status_code == 403`` 的断言必须写在测试函数体内，抽进 helper 后同样不会被计入。
"""

import pytest

ORIGIN = {"Origin": "http://testserver"}

# 合法格式、且库里不存在的 id（每个用例前 clean_tables 清空）。
ABSENT_ANNOUNCEMENT_IDS = [
    "00000000-0000-4000-8000-000000000000",
    "3f1c0f3e-9a4b-4c2d-8e7f-5a6b7c8d9e0f",
]


def _assert_forbidden(response, method: str, path: str) -> None:
    """状态码断言留在用例体内（扫描器只跟测试函数体）；这里查错误体与不泄漏。"""
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


@pytest.mark.parametrize("announcement_id", ABSENT_ANNOUNCEMENT_IDS)
def test_get_announcement_forbidden_without_read_permission(
    client, announcement_setup, switch_actor, announcement_id
):
    path = f"/api/v1/announcements/{announcement_id}"

    denied = switch_actor(announcement_setup["actors"]["no_permission"])
    response = client.get(path, headers={**ORIGIN, "X-CSRF-Token": denied["csrf"]})
    assert response.status_code == 403, ("GET", path, response.text)
    _assert_forbidden(response, "GET", path)

    # 正向对照：同一 path、有 announcements.read 的 actor → 404（资源确实不存在）。
    reader = switch_actor(announcement_setup["actors"]["reader"])
    control = client.get(path, headers={**ORIGIN, "X-CSRF-Token": reader["csrf"]})
    assert control.status_code == 404, ("control", path, control.text)
