from fastapi.testclient import TestClient
from task_manager.main import app

def test_health():
    response = TestClient(app).get('/health')
    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}

def test_openapi_available():
    response = TestClient(app).get('/openapi.json')
    assert response.status_code == 200
