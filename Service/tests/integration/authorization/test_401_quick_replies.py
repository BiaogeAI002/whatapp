"""401 未认证必拒：quick-replies 模块（数据驱动样板）。

用例表**不是手抄**，来自只读扫描器：

    TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py --json
    → 401.missing 中 path 以 /api/v1/quick-replies 开头的 5 条：
      GET /api/v1/quick-replies
      POST /api/v1/quick-replies
      GET /api/v1/quick-replies/{param}
      PATCH /api/v1/quick-replies/{param}
      DELETE /api/v1/quick-replies/{param}
    （扫描器 blob cf6389f1ff0ba11ed302518365214eefc8b6d8ac，main ffed87f）

为什么 id 用**库里不存在的合法 UUID**：这正是 401 的语义判据——认证必须先于
资源查找。若守卫挪到资源查找之后，这些请求的正确答案会变成 404；只有断言 401
才能证明「未认证」是决定结果的那一道。

每条不只断言状态码（否则就是空壳计数）：
1) 401；
2) 错误体 `code == "AUTH_REQUIRED"`（鉴权类错误，不是资源类）；
3) 错误体没有 `data` 键、`details` 为 None —— 未认证时不得泄漏任何资源内容。

写法约束（两条都被实测卡过，才写在这里）：
1) 响应必须**先赋值给变量再断言**：写成 `assert client.get(...).status_code == 401`
   时扫描器的 URL 绑定取不到（直接调用分支没有解开），不会被计入；
2) `status_code == 401` 断言**必须写在测试函数体内**：把它抽进
   `_assert_auth_required(...)` 这类共享 helper 后，扫描器只走测试函数体、不跟
   helper 里的 Compare，同样不会被计入。所以状态码一行动词保留在每个用例里，
   helper 只负责错误体/不泄漏的校验。
"""

import pytest

# 两个都合法、且都不在库里（库在每个用例前被 clean_tables 清空）。
ABSENT_REPLY_IDS = [
    "00000000-0000-4000-8000-000000000000",
    "3f1c0f3e-9a4b-4c2d-8e7f-5a6b7c8d9e0f",
]

# 16-128 个 ASCII 字符（IDEMPOTENCY_KEY_PATTERN）；写请求带齐契约要求的头，
# 确保 422/428 这些前置校验不会抢在 401 前面决定结果。
IDEMPOTENCY_KEY = "qa2-401-quick-replies-0001"


def _assert_auth_error_body(response, method: str, path: str) -> None:
    """状态码断言留在各用例体内（扫描器只跟测试函数体）；这里查错误体。"""
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


def test_list_requires_session(client):
    path = "/api/v1/quick-replies"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_create_requires_session(client):
    path = "/api/v1/quick-replies"
    response = client.post(
        path,
        json={"title": "未认证创建", "body": "不应落库"},
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
    )
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


@pytest.mark.parametrize("reply_id", ABSENT_REPLY_IDS)
def test_detail_requires_session_before_lookup(client, reply_id):
    path = f"/api/v1/quick-replies/{reply_id}"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


@pytest.mark.parametrize("reply_id", ABSENT_REPLY_IDS)
def test_patch_requires_session_before_lookup(client, reply_id):
    path = f"/api/v1/quick-replies/{reply_id}"
    response = client.patch(
        path,
        json={"title": "未认证修改"},
        headers={"If-Match": '"1"'},
    )
    assert response.status_code == 401, ("PATCH", path, response.text)
    _assert_auth_error_body(response, "PATCH", path)


@pytest.mark.parametrize("reply_id", ABSENT_REPLY_IDS)
def test_delete_requires_session_before_lookup(client, reply_id):
    path = f"/api/v1/quick-replies/{reply_id}"
    response = client.delete(path, headers={"If-Match": '"1"'})
    assert response.status_code == 401, ("DELETE", path, response.text)
    _assert_auth_error_body(response, "DELETE", path)
