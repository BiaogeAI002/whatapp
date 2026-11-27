"""403 权限门：contact-imports 两条变更路由（PATCH row-resolutions / POST confirm）。

用例对象来自扫描器 `403.missing`（基线 `776464d`）：

    PATCH /api/v1/contact-imports/{param}/row-resolutions
    POST  /api/v1/contact-imports/{param}/confirm

门清单（§7.4，动手前逐道读过 handler）：

  两条 handler 门序相同——都只调 `_guard(request, mutation=True)`
  （`contact_imports/api.py:37-46`）：
    M_SESSION 依赖 → _actor(401) → _require_permission("contacts.import", 403)
    → check_csrf(403：缺 Origin / 缺 token / 同源不符)
    → _if_match_version(428 缺头 / 400 非法头)
    → service(404 不存在 / 409 版本或状态冲突)

绕开了哪几道：

* 401：用同租户真实成员 `no_permission`（零权限码，登录直接 200 发会话），不是未认证请求。
* CSRF：`_guard` 里的 `check_csrf` 在权限门**之后**；这里带齐 Origin + 该会话 CSRF token，
  目的是让摘掉权限门后红在下一道门（404 资源查找），而不是撞上第二道 403。
* If-Match / Idempotency-Key：显式按正向形状带上（`"1"` 与 16+ 字符 key），
  避免 428 或 422 抢在权限门之前。
* 请求体：两条都用合法 schema（resolve 的 choices 用 64 位 hex ref + UUID row_id；
  confirm 的 source_hash / config_hash 都是 64 位 hex）。
* 资源：import_id 用随机 UUID（同租户、格式合法）。权限门先于查找，所以 403 与
  “这个导入是否存在”无关；摘掉权限门后才会落到 404——那正是门序的证据，不是 RED 不干净。

perm 类：同租户、同一端点、只差一个权限码，403 的替代解释已被排除（§7.1），
但仍同时断 status + code + message。
"""

import uuid

HEX64 = "a" * 64
IMPORT_ID = str(uuid.uuid4())
ORIGIN = "http://testserver"


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert response.json()["error"]["message"] == "权限不足"


def test_resolve_rows_without_contacts_import_is_forbidden(client, import_setup):
    actor = import_setup["switch"]("no_permission")
    denied = client.patch(
        f"/api/v1/contact-imports/{IMPORT_ID}/row-resolutions",
        json={
            "choices": [
                {"normalized_contact_ref": HEX64, "row_id": str(uuid.uuid4())},
            ],
        },
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"1"',
        },
    )
    _assert_forbidden(denied)


def test_confirm_without_contacts_import_is_forbidden(client, import_setup):
    actor = import_setup["switch"]("no_permission")
    denied = client.post(
        f"/api/v1/contact-imports/{IMPORT_ID}/confirm",
        json={"source_hash": HEX64, "config_hash": HEX64},
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": f"qa403-confirm-{uuid.uuid4().hex}",
        },
    )
    _assert_forbidden(denied)
