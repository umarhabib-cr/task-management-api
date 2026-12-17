import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from task_manager.db.base import Base
from task_manager.db.session import get_db
from task_manager.main import app
from task_manager.models import Project


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = testing_session()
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


def register_and_login(client: TestClient, email: str) -> dict:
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
    return login.json()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_project(client: TestClient, token: str, name: str = "Launch") -> dict:
    response = client.post(
        "/api/v1/projects",
        headers=auth(token),
        json={"name": name, "description": "Launch project"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_authenticated_project_task_and_comment_flow(client: TestClient):
    session = register_and_login(client, "owner@example.com")
    project = create_project(client, session["access_token"])
    project_id = project["id"]

    task_response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        headers=auth(session["access_token"]),
        json={"title": "Ship API", "priority": "high"},
    )
    assert task_response.status_code == 201, task_response.text
    task_id = task_response.json()["id"]

    comment_response = client.post(
        f"/api/v1/projects/{project_id}/tasks/{task_id}/comments",
        headers=auth(session["access_token"]),
        json={"content": "Ready for review"},
    )
    assert comment_response.status_code == 201, comment_response.text

    list_response = client.get(
        f"/api/v1/projects/{project_id}/tasks",
        headers=auth(session["access_token"]),
        params={"status": "todo", "priority": "high"},
    )
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1


def test_users_cannot_read_projects_they_do_not_belong_to(client: TestClient):
    owner = register_and_login(client, "owner2@example.com")
    outsider = register_and_login(client, "outsider@example.com")
    project = create_project(client, owner["access_token"], "Private project")

    response = client.get(
        f"/api/v1/projects/{project['id']}",
        headers=auth(outsider["access_token"]),
    )
    assert response.status_code == 404


def test_refresh_rotation_rejects_reuse_and_logout_revokes_session(client: TestClient):
    session = register_and_login(client, "refresh@example.com")
    old_refresh = session["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert rotated.status_code == 200, rotated.text
    next_refresh = rotated.json()["refresh_token"]
    assert next_refresh != old_refresh

    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert replay.status_code == 401

    # Replaying a rotated token revokes all sessions for that account.
    revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": next_refresh})
    assert revoked.status_code == 401

    fresh_login_response = client.post(
        "/api/v1/auth/login",
        data={"username": "refresh@example.com", "password": "strong-test-password"},
    )
    assert fresh_login_response.status_code == 200
    fresh_login = fresh_login_response.json()
    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": fresh_login["refresh_token"]},
    )
    assert logout.status_code == 204
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": fresh_login["refresh_token"]},
    ).status_code == 401


def test_change_password_revokes_refresh_sessions(client: TestClient):
    session = register_and_login(client, "password@example.com")
    changed = client.post(
        "/api/v1/auth/change-password",
        headers=auth(session["access_token"]),
        json={
            "current_password": "strong-test-password",
            "new_password": "an-even-stronger-password",
        },
    )
    assert changed.status_code == 204
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": session["refresh_token"]},
    ).status_code == 401

    old_login = client.post(
        "/api/v1/auth/login",
        data={"username": "password@example.com", "password": "strong-test-password"},
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login",
        data={"username": "password@example.com", "password": "an-even-stronger-password"},
    )
    assert new_login.status_code == 200


def test_project_invitation_requires_matching_email_and_is_single_use(client: TestClient):
    owner = register_and_login(client, "invite-owner@example.com")
    invited = register_and_login(client, "invite-member@example.com")
    wrong_user = register_and_login(client, "wrong-user@example.com")
    project = create_project(client, owner["access_token"], "Invitations")
    project_id = project["id"]

    invitation_response = client.post(
        f"/api/v1/projects/{project_id}/invitations",
        headers=auth(owner["access_token"]),
        json={"email": "invite-member@example.com", "role": "member"},
    )
    assert invitation_response.status_code == 201, invitation_response.text
    invitation = invitation_response.json()
    assert "token" in invitation

    wrong_accept = client.post(
        "/api/v1/projects/invitations/accept",
        headers=auth(wrong_user["access_token"]),
        json={"token": invitation["token"]},
    )
    assert wrong_accept.status_code == 403

    accepted = client.post(
        "/api/v1/projects/invitations/accept",
        headers=auth(invited["access_token"]),
        json={"token": invitation["token"]},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["project_id"] == project_id

    repeated = client.post(
        "/api/v1/projects/invitations/accept",
        headers=auth(invited["access_token"]),
        json={"token": invitation["token"]},
    )
    assert repeated.status_code == 409


def test_project_invitation_token_is_not_stored_in_plaintext(client: TestClient):
    owner = register_and_login(client, "hash-owner@example.com")
    create_project(client, owner["access_token"], "Token storage")
    session = app.dependency_overrides[get_db]()
    db = next(session)
    try:
        project = db.scalar(select(Project).where(Project.name == "Token storage"))
        response = client.post(
            f"/api/v1/projects/{project.id}/invitations",
            headers=auth(owner["access_token"]),
            json={"email": "hash-invitee@example.com"},
        )
        assert response.status_code == 201
        raw = response.json()["token"]
        from task_manager.models import ProjectInvitation
        invite = db.scalar(select(ProjectInvitation).where(ProjectInvitation.email == "hash-invitee@example.com"))
        assert invite is not None
        assert invite.token_hash != raw
        assert len(invite.token_hash) == 64
    finally:
        session.close()


def test_project_summary_and_activity_are_project_scoped(client: TestClient):
    owner = register_and_login(client, "summary-owner@example.com")
    project = create_project(client, owner["access_token"], "Reporting")
    project_id = project["id"]

    created = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        headers=auth(owner["access_token"]),
        json={"title": "Prepare release", "priority": "urgent", "status": "in_progress"},
    )
    assert created.status_code == 201, created.text
    completed = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        headers=auth(owner["access_token"]),
        json={"title": "Write tests", "priority": "low", "status": "done"},
    )
    assert completed.status_code == 201, completed.text

    summary = client.get(f"/api/v1/projects/{project_id}/summary", headers=auth(owner["access_token"]))
    assert summary.status_code == 200, summary.text
    assert summary.json()["member_count"] == 1
    assert summary.json()["total_tasks"] == 2
    assert summary.json()["open_tasks"] == 1
    assert summary.json()["completed_tasks"] == 1
    assert summary.json()["status_counts"]["in_progress"] == 1
    assert summary.json()["priority_counts"]["urgent"] == 1

    activity = client.get(f"/api/v1/projects/{project_id}/activity", headers=auth(owner["access_token"]))
    assert activity.status_code == 200, activity.text
    actions = [event["action"] for event in activity.json()]
    assert "project.created" in actions
    assert actions.count("task.created") == 2


def test_project_ownership_can_be_transferred_to_an_existing_member(client: TestClient):
    owner = register_and_login(client, "transfer-owner@example.com")
    member = register_and_login(client, "transfer-member@example.com")
    project = create_project(client, owner["access_token"], "Ownership transfer")
    project_id = project["id"]

    add = client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=auth(owner["access_token"]),
        json={"user_id": get_user_id(client, member["access_token"])},
    )
    assert add.status_code == 201, add.text

    transferred = client.post(
        f"/api/v1/projects/{project_id}/transfer-ownership",
        headers=auth(owner["access_token"]),
        json={"user_id": get_user_id(client, member["access_token"]), "role": "member"},
    )
    assert transferred.status_code == 200, transferred.text
    assert transferred.json()["role"] == "owner"

    denied = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=auth(owner["access_token"]),
        json={"name": "Former owner"},
    )
    assert denied.status_code == 403


def get_user_id(client: TestClient, access_token: str) -> str:
    response = client.get("/api/v1/auth/me", headers=auth(access_token))
    assert response.status_code == 200, response.text
    return response.json()["id"]
