from task_manager.db.base import Base
from task_manager.models import (
    Comment,
    Project,
    ProjectActivity,
    ProjectInvitation,
    ProjectMembership,
    RefreshToken,
    Task,
    User,
)


def test_all_expected_tables_are_registered():
    assert set(Base.metadata.tables) == {
        "users",
        "projects",
        "project_memberships",
        "tasks",
        "comments",
        "refresh_tokens",
        "project_invitations",
        "project_activities",
    }


def test_database_column_names_match_existing_neon_schema():
    assert "created_by_id" in Project.__table__.columns
    assert "membership_role" in ProjectMembership.__table__.columns
    assert "joined_at" in ProjectMembership.__table__.columns
    assert "created_by_id" in Task.__table__.columns
    assert "assigned_to_id" in Task.__table__.columns


def test_expected_indexes_are_defined():
    assert {"ix_users_email"} <= {index.name for index in User.__table__.indexes}
    assert {"ix_project_memberships_user_id"} <= {
        index.name for index in ProjectMembership.__table__.indexes
    }
    assert {
        "ix_tasks_project_status",
        "ix_tasks_project_priority",
        "ix_tasks_assigned_to_id",
    } <= {index.name for index in Task.__table__.indexes}
    assert {"ix_comments_task_created_at"} <= {
        index.name for index in Comment.__table__.indexes
    }
    assert {"ix_refresh_tokens_user_id", "ix_refresh_tokens_expires_at"} <= {
        index.name for index in RefreshToken.__table__.indexes
    }
    assert {"ix_project_invitations_project_email", "ix_project_invitations_expires_at"} <= {
        index.name for index in ProjectInvitation.__table__.indexes
    }
    assert {"ix_project_activities_project_created", "ix_project_activities_actor"} <= {
        index.name for index in ProjectActivity.__table__.indexes
    }
