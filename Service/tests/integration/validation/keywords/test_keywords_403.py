"""403 负向覆盖：keywords 模块 7 格 —— 有效会话 + 缺权限必拒。

逐格定类（四类来源里唯一追得到的一类）：

    格                                        handler → 权限门                  来源
    GET    /keyword-rules/{id}                api.py:93  → :94   keyword_rules.read    perm
    PATCH  /keyword-rules/{id}                api.py:168 → :174  keyword_rules.write   perm
    DELETE /keyword-rules/{id}                api.py:207 → :208  keyword_rules.write   perm
    GET    /keyword-monitor/summary           api.py:227 → :228  keyword_hits.read     perm
    POST   /keyword-view-baselines            api.py:286 → :287  keyword_hits.read     perm
    POST   /keyword-scans                     api.py:305 → :310  keyword_scan.run      perm
    GET    /keyword-scans/{id}                api.py:333 → :334  keyword_scan.run      perm

七格都只经 `_member_context`（`keywords/api.py:39-52`）：`_actor`（无会话 → 401）
之后立即 `_require_permission`（`identity/api.py:178-179`，raise FORBIDDEN/403），
CSRF 与 If-Match 都在它之后。因此：

* 负向一律用 `no_permission` actor（active 会话、权限码为空），并带**同源 Origin +
  该会话自己的正确 CSRF token + 正确 If-Match**——只让「权限码」这一项缺失。
  否则 CSRF 失败同样是 403，会假绿。
* 正向反证必须换回有码的 actor 并拿到真实业务码（200/200/204/200/200/202/200），
  证明 403 来自权限门、而不是所有请求都会 403。
* 负向用**真实存在的资源 id**（先用 writer 建好）：若权限门被摘掉，请求会返回 200
  而不是 404，RED 才是「断言 403、实得 200」这种可判的失败。
"""

from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, version: int | str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create_rule(client, actor: dict, *, key: str) -> dict:
    response = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "403 预算", "mode": "contains", "enabled": True},
        headers={**_headers(actor["csrf"]), "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_scan(client, actor: dict) -> dict:
    now = datetime.now(UTC)
    response = client.post(
        "/api/v1/keyword-scans",
        json={
            "mode": "range",
            "from_at": (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "to_at": now.isoformat().replace("+00:00", "Z"),
        },
        headers=_headers(actor["csrf"]),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _login(client, setup, name: str) -> dict:
    """`keyword_setup["switch"]` 收 actor 字典，不是名字。"""
    return setup["switch"](setup["actors"][name])


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_keyword_rule_detail_forbidden_without_read_permission(client, keyword_setup):
    rule = _create_rule(client, _login(client, keyword_setup, "writer"), key="kw403-rule-detail")

    _login(client, keyword_setup, "no_permission")
    denied = client.get(f"/api/v1/keyword-rules/{rule['id']}", headers=ORIGIN)
    _assert_forbidden(denied)

    _login(client, keyword_setup, "writer")
    allowed = client.get(f"/api/v1/keyword-rules/{rule['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_patch_keyword_rule_forbidden_without_write_permission(client, keyword_setup):
    rule = _create_rule(client, _login(client, keyword_setup, "writer"), key="kw403-rule-patch")

    denied_actor = _login(client, keyword_setup, "no_permission")
    denied = client.patch(
        f"/api/v1/keyword-rules/{rule['id']}",
        json={"enabled": False},
        headers=_headers(denied_actor["csrf"], version=rule["version"]),
    )
    _assert_forbidden(denied)

    allowed_actor = _login(client, keyword_setup, "writer")
    allowed = client.patch(
        f"/api/v1/keyword-rules/{rule['id']}",
        json={"enabled": False},
        headers=_headers(allowed_actor["csrf"], version=rule["version"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_delete_keyword_rule_forbidden_without_write_permission(client, keyword_setup):
    rule = _create_rule(client, _login(client, keyword_setup, "writer"), key="kw403-rule-delete")

    denied_actor = _login(client, keyword_setup, "no_permission")
    denied = client.delete(
        f"/api/v1/keyword-rules/{rule['id']}",
        headers=_headers(denied_actor["csrf"], version=rule["version"]),
    )
    _assert_forbidden(denied)

    allowed_actor = _login(client, keyword_setup, "writer")
    allowed = client.delete(
        f"/api/v1/keyword-rules/{rule['id']}",
        headers=_headers(allowed_actor["csrf"], version=rule["version"]),
    )
    assert allowed.status_code == 204, allowed.text


def test_keyword_monitor_summary_forbidden_without_hits_permission(
    client,
    keyword_setup,
):

    _login(client, keyword_setup, "no_permission")
    denied = client.get("/api/v1/keyword-monitor/summary", headers=ORIGIN)
    _assert_forbidden(denied)

    _login(client, keyword_setup, "hits_only")
    allowed = client.get("/api/v1/keyword-monitor/summary", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_keyword_view_baseline_forbidden_without_hits_permission(
    client,
    keyword_setup,
):

    denied_actor = _login(client, keyword_setup, "no_permission")
    denied = client.post(
        "/api/v1/keyword-view-baselines",
        json={},
        headers=_headers(denied_actor["csrf"]),
    )
    _assert_forbidden(denied)

    allowed_actor = _login(client, keyword_setup, "hits_only")
    allowed = client.post(
        "/api/v1/keyword-view-baselines",
        json={},
        headers=_headers(allowed_actor["csrf"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_keyword_scan_create_forbidden_without_scan_permission(client, keyword_setup):

    denied_actor = _login(client, keyword_setup, "no_permission")
    denied = client.post(
        "/api/v1/keyword-scans",
        json={
            "mode": "range",
            "from_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "to_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        },
        headers=_headers(denied_actor["csrf"]),
    )
    _assert_forbidden(denied)

    allowed_actor = _login(client, keyword_setup, "scan_operator")
    allowed = client.post(
        "/api/v1/keyword-scans",
        json={
            "mode": "range",
            "from_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "to_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        },
        headers=_headers(allowed_actor["csrf"]),
    )
    assert allowed.status_code == 202, allowed.text


def test_keyword_scan_detail_forbidden_without_scan_permission(client, keyword_setup):
    scan = _create_scan(client, _login(client, keyword_setup, "scan_operator"))

    _login(client, keyword_setup, "no_permission")
    denied = client.get(f"/api/v1/keyword-scans/{scan['id']}", headers=ORIGIN)
    _assert_forbidden(denied)

    _login(client, keyword_setup, "scan_operator")
    allowed = client.get(f"/api/v1/keyword-scans/{scan['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
