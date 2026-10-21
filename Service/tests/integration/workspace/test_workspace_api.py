"""API04 路由集成：M 会话门、tenant.read 门、partial 显式降级与目录白名单。"""

_ORIGIN = {"Origin": "http://testserver"}


def test_dashboard_and_products_require_m_session(client):
    for path in ("/api/v1/dashboard", "/api/v1/products"):
        response = client.get(path, headers=_ORIGIN)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_dashboard_and_products_require_tenant_read(client, seed_operator):
    seed_operator(codes=())
    for path in ("/api/v1/dashboard", "/api/v1/products"):
        response = client.get(path, headers=_ORIGIN)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"


def test_dashboard_returns_explicit_partial_without_data_sources(client, seed_operator):
    seed_operator(codes=("tenant.read",))
    response = client.get("/api/v1/dashboard", headers=_ORIGIN)
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"data", "trace_id"}
    data = body["data"]
    assert set(data.keys()) == {"status", "metrics", "recent_conversations", "rankings", "errors"}
    # T10 数据模型落地前固定 partial：不伪造 KPI，也不用零填补（AC04.03）
    assert data["status"] == "partial"
    assert data["metrics"] is None
    assert data["recent_conversations"] == []
    assert data["rankings"] == []
    assert data["errors"] == [
        {"source": "metrics", "code": "SOURCE_NOT_READY"},
        {"source": "recent_conversations", "code": "SOURCE_NOT_READY"},
        {"source": "rankings", "code": "SOURCE_NOT_READY"},
    ]


def test_products_return_closed_catalog_whitelist(client, seed_operator):
    seed_operator(codes=("tenant.read",))
    response = client.get("/api/v1/products", headers=_ORIGIN)
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"data", "trace_id"}
    items = body["data"]
    assert {item["code"] for item in items} == {
        "whatsapp_business_messaging",
        "contact_management",
        "analytics",
        "api_access",
    }
    for item in items:
        assert set(item.keys()) == {"code", "name", "availability", "reason_code"}
        # DEC12：能力未核实前一律 unverified，不假装支持（AC04.02）
        assert item["availability"] == "unverified"
        assert item["reason_code"] == "CAPABILITY_UNVERIFIED"
