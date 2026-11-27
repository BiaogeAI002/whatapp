"""403 权限门：workspace 的 dashboard / products 两格（perm 类，同一道门）。

门清单（§7.4，动手前逐道读过 handler）：

  GET /api/v1/dashboard（workspace/api.py:41-42）
    `_actor(request)`（模块自有：缺 Cookie / 会话无效 → 401）
    → `_require_tenant_read(view)`（缺 `tenant.read` → 403「权限不足」，:35-39 固定文案）
    → 直接构造 partial 视图（无下游门）
  GET /api/v1/products（workspace/api.py:63-64）
    同一 `_actor` + 同一 `_require_tenant_read`，门后返回 PRODUCT_CATALOG

本文件绕开的门：
* 401：用同租户**零权限**成员（`codes=()`，不含任何 ADMIN 码，按 §7.5 登录直接 200 发会话），
  不是未认证请求——否则测到的是 401 而不是 403。
* 422/CSRF/If-Match：两个端点都没有请求体、路径参数、mutation 语义，不存在这些门。

判据：403 + `code == "FORBIDDEN"` + `message == "权限不足"`；两格共享同一门，
所以两格必须在同一文件里各断言一次（同一门不等于同一格）。
反证：同租户持 `tenant.read` 的成员 → 200，证明 403 是缺码而不是别的原因。
"""


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == "权限不足", payload
    assert payload["error"]["details"] is None, payload


def test_dashboard_without_tenant_read_is_forbidden(client, seed_operator):
    # 零权限成员：登录 200，权限面里没有 tenant.read
    seed_operator(login_name="ws-denied-dash", codes=())

    denied = client.get("/api/v1/dashboard")
    _assert_forbidden(denied)

    # 反证：同一端点、同租户、只差 tenant.read → 200
    seed_operator(login_name="ws-reader-dash", codes=("tenant.read",))
    allowed = client.get("/api/v1/dashboard")
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["status"] == "partial"


def test_products_without_tenant_read_is_forbidden(client, seed_operator):
    seed_operator(login_name="ws-denied-prod", codes=())

    denied = client.get("/api/v1/products")
    _assert_forbidden(denied)

    seed_operator(login_name="ws-reader-prod", codes=("tenant.read",))
    allowed = client.get("/api/v1/products")
    assert allowed.status_code == 200, allowed.text
    assert isinstance(allowed.json()["data"], list)
