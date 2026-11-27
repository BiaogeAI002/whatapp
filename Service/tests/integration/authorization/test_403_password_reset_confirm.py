"""403 跨站 Origin 门：POST /auth/password-resets/confirm 一格。

门清单（§7.4，逐门说明）：

  POST /api/v1/auth/password-resets/confirm（identity/api.py:491-507）
    **无会话依赖**（`openapi_extra: {"security": []}`），所以没有 401 门。
    第一句就是内联 Origin 守卫：
      `if not same_origin(request): raise ServiceError(FORBIDDEN, "Origin 校验失败", 403)`
    → 守卫之后才是 `reset_svc.confirm_reset(token, new_password)`：
      未知令牌 404、已消费 409、过期 410、成功 204。

  因此本格既不属「权限门」也不属「CSRF 门」，是这 10 格 403 里唯一的 Origin 门：
  负向请求带**跨站 Origin**，同源反证拿到的是下一道门（404 未知令牌），不是放行。

不能拿既有用例顶替：`test_403_auth_origin.py` 覆盖的是 `POST /auth/password-resets`
（申请），扫描器按「方法 + 路径」精确匹配，`/password-resets/confirm` 是另一个端点。
"""

CROSS_SITE = {"Origin": "https://evil.example"}
ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "brand-new-password-123"


def test_confirm_password_reset_from_cross_site_is_forbidden(client):
    response = client.post(
        "/api/v1/auth/password-resets/confirm",
        json={"token": "synthetic-reset-token", "new_password": _PASSWORD},
        headers=CROSS_SITE,
    )
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == "Origin 校验失败", payload
    assert payload["error"]["details"] is None, payload

    # 反证：同一份合法请求体换成同源 Origin → 守卫放行，落到下一道门（未知令牌 404）。
    # 这里不期望 2xx：token 是合成的，业务层必然拒；关键是它不再是 Origin 403。
    same_origin = client.post(
        "/api/v1/auth/password-resets/confirm",
        json={"token": "synthetic-reset-token", "new_password": _PASSWORD},
        headers=ORIGIN,
    )
    assert same_origin.status_code == 404, same_origin.text
    assert same_origin.json()["error"]["code"] == "RESOURCE_NOT_FOUND", same_origin.text
