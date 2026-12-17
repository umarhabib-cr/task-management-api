from fastapi.testclient import TestClient

from task_manager.main import app


def test_health():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"


def test_readiness():
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_openapi_available_in_development():
    response = TestClient(app).get("/openapi.json")
    assert response.status_code == 200
