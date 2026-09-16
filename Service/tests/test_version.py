from starlette.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_version_shape_and_values():
    client = TestClient(create_app(Settings(app_env="test")))
    resp = client.get("/version")
    assert resp.status_code == 200
    assert resp.json() == {"service_version": "0.1.0", "api_version": "0.3.0"}
