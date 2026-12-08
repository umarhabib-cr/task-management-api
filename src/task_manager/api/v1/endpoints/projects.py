import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from task_manager.api.deps import get_current_user
from task_manager.db.session import get_db
from task_manager.models import Project, ProjectMembership, User
from task_manager.models.project_membership import MembershipRole
from task_manager.schemas import ProjectCreate, ProjectRead

router = APIRouter()

def ensure_member(db: Session, project_id: uuid.UUID, user: User):
    if user.role.value == "admin":
        return
    membership = db.scalar(select(ProjectMembership).where(ProjectMembership.project_id == project_id, ProjectMembership.user_id == user.id))
    if not membership:
        raise HTTPException(404, "Project not found")

@router.post("", response_model=ProjectRead, status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    project = Project(name=payload.name, description=payload.description, created_by=user.id)
    db.add(project)
    db.flush()
    db.add(ProjectMembership(project_id=project.id, user_id=user.id, role=MembershipRole.owner))
    db.commit()
    db.refresh(project)
    return project

@router.get("", response_model=list[ProjectRead])
def list_projects(skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Project).join(ProjectMembership).where(ProjectMembership.user_id == user.id).offset(skip).limit(limit)
    if user.role.value == "admin":
        stmt = select(Project).offset(skip).limit(limit)
    return list(db.scalars(stmt))

@router.get("/{project_id}", response_model=ProjectRead)
def get_project(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    ensure_member(db, project_id, user)
    return project

@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    ensure_member(db, project_id, user)
    membership = db.scalar(select(ProjectMembership).where(ProjectMembership.project_id == project_id, ProjectMembership.user_id == user.id))
    if user.role.value != "admin" and (not membership or membership.role != MembershipRole.owner):
        raise HTTPException(403, "Only project owners can delete a project")
    db.delete(project)
    db.commit()
