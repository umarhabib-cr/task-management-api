import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from task_manager.activity import record_project_activity
from task_manager.api.deps import get_current_user
from task_manager.db.session import get_db
from task_manager.models import (
    Project,
    ProjectActivity,
    ProjectInvitation,
    ProjectMembership,
    Task,
    User,
)
from task_manager.models.project_membership import MembershipRole
from task_manager.models.task import TaskPriority, TaskStatus
from task_manager.schemas import (
    MemberWorkload,
    ProjectActivityRead,
    ProjectInvitationAccept,
    ProjectInvitationCreate,
    ProjectInvitationCreated,
    ProjectInvitationRead,
    ProjectSummary,
)

router = APIRouter()
INVITATION_TTL_DAYS = 7


def _membership(db: Session, project_id: uuid.UUID, user: User) -> ProjectMembership | None:
    if not db.get(Project, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user.id,
        )
    )


def _require_owner(membership: ProjectMembership | None, user: User) -> None:
    if user.role.value != "admin" and (
        membership is None or membership.role != MembershipRole.owner
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Project owner access required")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post("/invitations/accept", response_model=ProjectSummary)
def accept_project_invitation(
    payload: ProjectInvitationAccept,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    invitation = db.scalar(
        select(ProjectInvitation).where(ProjectInvitation.token_hash == _token_hash(payload.token))
    )
    if not invitation:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    if invitation.email.lower() != user.email.lower():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This invitation belongs to a different email address")
    project = db.get(Project, invitation.project_id)
    if not project:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project no longer exists")
    if db.scalar(
        select(ProjectMembership.id).where(
            ProjectMembership.project_id == invitation.project_id,
            ProjectMembership.user_id == user.id,
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already a member of this project")

    now = datetime.now(UTC)
    consumed = db.execute(
        update(ProjectInvitation)
        .where(
            ProjectInvitation.id == invitation.id,
            ProjectInvitation.accepted_at.is_(None),
            ProjectInvitation.expires_at > now,
        )
        .values(accepted_at=now)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation is expired or has already been used")

    db.add(
        ProjectMembership(
            project_id=invitation.project_id,
            user_id=user.id,
            role=invitation.role,
        )
    )
    record_project_activity(
        db,
        invitation.project_id,
        user.id,
        "project.invitation_accepted",
        "ProjectInvitation",
        invitation.id,
        {"email": user.email, "role": invitation.role.value},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Invitation has already been accepted")
    return project_summary(invitation.project_id, db, user)



@router.post(
    "/{project_id}/invitations",
    response_model=ProjectInvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_project_invitation(
    project_id: uuid.UUID,
    payload: ProjectInvitationCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = _membership(db, project_id, user)
    _require_owner(membership, user)
    if payload.role == MembershipRole.owner:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Project ownership cannot be assigned through an invitation")

    email = str(payload.email).strip().lower()
    target_user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if target_user and db.scalar(
        select(ProjectMembership.id).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == target_user.id,
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "User is already a project member")

    now = datetime.now(UTC)
    pending = db.scalar(
        select(ProjectInvitation).where(
            ProjectInvitation.project_id == project_id,
            ProjectInvitation.email == email,
            ProjectInvitation.accepted_at.is_(None),
            ProjectInvitation.expires_at > now,
        )
    )
    if pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "A pending invitation already exists for this email")

    raw_token = secrets.token_urlsafe(40)
    invitation = ProjectInvitation(
        project_id=project_id,
        email=email,
        token_hash=_token_hash(raw_token),
        invited_by_id=user.id,
        role=payload.role,
        expires_at=now + timedelta(days=INVITATION_TTL_DAYS),
    )
    db.add(invitation)
    record_project_activity(
        db,
        project_id,
        user.id,
        "project.invitation_created",
        "ProjectInvitation",
        details={"email": email, "role": payload.role.value},
    )
    db.commit()
    db.refresh(invitation)
    response = ProjectInvitationCreated.model_validate(invitation)
    return response.model_copy(update={"token": raw_token})


@router.get(
    "/{project_id}/invitations",
    response_model=list[ProjectInvitationRead],
)
def list_project_invitations(
    project_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = _membership(db, project_id, user)
    _require_owner(membership, user)
    now = datetime.now(UTC)
    return list(
        db.scalars(
            select(ProjectInvitation)
            .where(
                ProjectInvitation.project_id == project_id,
                ProjectInvitation.accepted_at.is_(None),
                ProjectInvitation.expires_at > now,
            )
            .order_by(ProjectInvitation.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
    )


@router.delete(
    "/{project_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_project_invitation(
    project_id: uuid.UUID,
    invitation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = _membership(db, project_id, user)
    _require_owner(membership, user)
    invitation = db.scalar(
        select(ProjectInvitation).where(
            ProjectInvitation.id == invitation_id,
            ProjectInvitation.project_id == project_id,
            ProjectInvitation.accepted_at.is_(None),
        )
    )
    if not invitation:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pending invitation not found")
    db.delete(invitation)
    record_project_activity(
        db,
        project_id,
        user.id,
        "project.invitation_revoked",
        "ProjectInvitation",
        invitation_id,
        {"email": invitation.email},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/activity", response_model=list[ProjectActivityRead])
def list_project_activity(
    project_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = _membership(db, project_id, user)
    if user.role.value != "admin" and membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return list(
        db.scalars(
            select(ProjectActivity)
            .where(ProjectActivity.project_id == project_id)
            .order_by(ProjectActivity.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
    )


def project_summary(project_id: uuid.UUID, db: Session, user: User) -> ProjectSummary:
    membership = _membership(db, project_id, user)
    if user.role.value != "admin" and membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")

    total_tasks = db.scalar(
        select(func.count(Task.id)).where(Task.project_id == project_id)
    ) or 0
    member_count = db.scalar(
        select(func.count(ProjectMembership.id)).where(ProjectMembership.project_id == project_id)
    ) or 0
    status_counts = {
        item.value: (
            db.scalar(
                select(func.count(Task.id)).where(
                    Task.project_id == project_id,
                    Task.status == item,
                )
            ) or 0
        )
        for item in TaskStatus
    }
    priority_counts = {
        item.value: (
            db.scalar(
                select(func.count(Task.id)).where(
                    Task.project_id == project_id,
                    Task.priority == item,
                )
            ) or 0
        )
        for item in TaskPriority
    }
    now = datetime.now(UTC)
    overdue_tasks = db.scalar(
        select(func.count(Task.id)).where(
            Task.project_id == project_id,
            Task.due_date.is_not(None),
            Task.due_date < now,
            Task.status != TaskStatus.done,
        )
    ) or 0
    workload_rows = db.execute(
        select(Task.assigned_to, func.count(Task.id))
        .where(Task.project_id == project_id, Task.assigned_to.is_not(None))
        .group_by(Task.assigned_to)
        .order_by(func.count(Task.id).desc())
    ).all()
    return ProjectSummary(
        project_id=project_id,
        member_count=member_count,
        total_tasks=total_tasks,
        open_tasks=total_tasks - status_counts[TaskStatus.done.value],
        completed_tasks=status_counts[TaskStatus.done.value],
        overdue_tasks=overdue_tasks,
        status_counts=status_counts,
        priority_counts=priority_counts,
        member_workload=[
            MemberWorkload(user_id=user_id, task_count=count)
            for user_id, count in workload_rows
        ],
    )


@router.get("/{project_id}/summary", response_model=ProjectSummary)
def get_project_summary(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return project_summary(project_id, db, user)
