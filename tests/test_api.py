import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from task_manager.db.base import Base
from task_manager.db.session import get_db
from task_manager.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register_and_login(client: TestClient, email: str) -> str:
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Test User",
            "password": "strong-test-password",
        },
    )
    assert registration.status_code == 201, registration.text
    login = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "strong-test-password"},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def test_authenticated_project_task_and_comment_flow(client: TestClient):
    token = register_and_login(client, "owner@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    project_response = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "Launch", "description": "Launch project"},
    )
    assert project_response.status_code == 201, project_response.text
    project_id = project_response.json()["id"]

    task_response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        headers=headers,
        json={"title": "Ship API", "priority": "high"},
    )
    assert task_response.status_code == 201, task_response.text
    task_id = task_response.json()["id"]

    comment_response = client.post(
        f"/api/v1/projects/{project_id}/tasks/{task_id}/comments",
        headers=headers,
        json={"content": "Ready for review"},
    )
    assert comment_response.status_code == 201, comment_response.text

    list_response = client.get(
        f"/api/v1/projects/{project_id}/tasks",
        headers=headers,
        params={"status": "todo", "priority": "high"},
    )
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1


def test_users_cannot_read_projects_they_do_not_belong_to(client: TestClient):
    owner_token = register_and_login(client, "owner2@example.com")
    outsider_token = register_and_login(client, "outsider@example.com")
    project = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"name": "Private project"},
    ).json()

    response = client.get(
        f"/api/v1/projects/{project['id']}",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert response.status_code == 404
