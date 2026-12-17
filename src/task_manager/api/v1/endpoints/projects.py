import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from task_manager.activity import record_project_activity
from task_manager.api.deps import get_current_user
from task_manager.db.session import get_db
from task_manager.models import Project, ProjectMembership, User
from task_manager.models.project_membership import MembershipRole
from task_manager.schemas import (
    MembershipCreate,
    MembershipRead,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)

router = APIRouter()


def get_project_access(db: Session, project_id: uuid.UUID, user: User) -> ProjectMembership | None:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    membership = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user.id,
        )
    )
    if user.role.value != "admin" and membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return membership


def require_project_owner(membership: ProjectMembership | None, user: User) -> None:
    if user.role.value != "admin" and (
        membership is None or membership.role != MembershipRole.owner
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Project owner access required")


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    project = Project(name=payload.name, description=payload.description, created_by=user.id)
    db.add(project)
    db.flush()
    db.add(
        ProjectMembership(
            project_id=project.id,
            user_id=user.id,
            role=MembershipRole.owner,
        )
    )
    record_project_activity(
        db, project.id, user.id, "project.created", "Project", project.id,
        {"name": project.name},
    )
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Project).order_by(Project.created_at.desc()).offset(skip).limit(limit)
    if user.role.value != "admin":
        stmt = (
            select(Project)
            .join(ProjectMembership)
            .where(ProjectMembership.user_id == user.id)
            .order_by(Project.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
    return list(db.scalars(stmt).unique())


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    get_project_access(db, project_id, user)
    return db.get(Project, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = get_project_access(db, project_id, user)
    require_project_owner(membership, user)
    project = db.get(Project, project_id)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(project, key, value)
    if changes:
        record_project_activity(
            db, project_id, user.id, "project.updated", "Project", project_id,
            {"fields": sorted(changes.keys())},
        )
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = get_project_access(db, project_id, user)
    require_project_owner(membership, user)
    project = db.get(Project, project_id)
    db.delete(project)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/members", response_model=list[MembershipRead])
def list_members(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    get_project_access(db, project_id, user)
    return list(
        db.scalars(
            select(ProjectMembership)
            .where(ProjectMembership.project_id == project_id)
            .order_by(ProjectMembership.joined_at)
        )
    )


@router.post(
    "/{project_id}/members",
    response_model=MembershipRead,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    project_id: uuid.UUID,
    payload: MembershipCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = get_project_access(db, project_id, user)
    require_project_owner(membership, user)
    if payload.role == MembershipRole.owner:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Use the ownership-transfer endpoint to assign project ownership")
    target_user = db.get(User, payload.user_id)
    if not target_user or not target_user.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Active user not found")
    existing = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == payload.user_id,
        )
    )
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "User is already a project member")
    new_membership = ProjectMembership(
        project_id=project_id,
        user_id=payload.user_id,
        role=payload.role,
    )
    db.add(new_membership)
    record_project_activity(
        db, project_id, user.id, "project.member_added", "ProjectMembership",
        details={"member_user_id": str(payload.user_id), "role": payload.role.value},
    )
    db.commit()
    db.refresh(new_membership)
    return new_membership


@router.post("/{project_id}/transfer-ownership", response_model=MembershipRead)
def transfer_project_ownership(
    project_id: uuid.UUID,
    payload: MembershipCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    current_membership = get_project_access(db, project_id, user)
    require_project_owner(current_membership, user)
    target = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == payload.user_id,
        )
    )
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The new owner must already be a project member")
    if target.user_id == user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already own this project")
    current_owner = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.role == MembershipRole.owner,
        )
    )
    if current_owner is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The project owner record is missing")
    current_owner.role = MembershipRole.member
    target.role = MembershipRole.owner
    record_project_activity(
        db, project_id, user.id, "project.ownership_transferred", "ProjectMembership",
        target.id, {"new_owner_user_id": str(target.user_id)},
    )
    db.commit()
    db.refresh(target)
    return target


@router.delete("/{project_id}/members/{member_user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    project_id: uuid.UUID,
    member_user_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = get_project_access(db, project_id, user)
    require_project_owner(membership, user)
    target = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == member_user_id,
        )
    )
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project member not found")
    if target.role == MembershipRole.owner:
        raise HTTPException(status.HTTP_409_CONFLICT, "Transfer ownership before removing the owner")
    db.delete(target)
    record_project_activity(
        db, project_id, user.id, "project.member_removed", "ProjectMembership",
        target.id, {"member_user_id": str(member_user_id)},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
