from starlette.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_health_ok_without_db():
    # /health 不依赖数据库：配置里没有 database_url 也必须 200
    client = TestClient(create_app(Settings(app_env="test")))
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
