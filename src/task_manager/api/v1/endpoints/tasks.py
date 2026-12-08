import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from task_manager.api.deps import get_current_user
from task_manager.db.session import get_db
from task_manager.models import Comment, ProjectMembership, Task, User
from task_manager.schemas import CommentCreate, CommentRead, TaskCreate, TaskRead, TaskUpdate

router = APIRouter()

def check_access(db: Session, project_id: uuid.UUID, user: User):
    if user.role.value == "admin":
        return
    allowed = db.scalar(select(ProjectMembership.id).where(ProjectMembership.project_id == project_id, ProjectMembership.user_id == user.id))
    if not allowed:
        raise HTTPException(404, "Project not found")

@router.post("", response_model=TaskRead, status_code=201)
def create_task(project_id: uuid.UUID, payload: TaskCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    task = Task(project_id=project_id, created_by=user.id, **payload.model_dump())
    db.add(task)
    db.commit()
    db.refresh(task)
    return task

@router.get("", response_model=list[TaskRead])
def list_tasks(project_id: uuid.UUID, status: str | None = None, priority: str | None = None, skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    stmt = select(Task).where(Task.project_id == project_id)
    if status:
        stmt = stmt.where(Task.status == status)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    return list(db.scalars(stmt.order_by(Task.created_at.desc()).offset(skip).limit(limit)))

@router.get("/{task_id}", response_model=TaskRead)
def get_task(project_id: uuid.UUID, task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(404, "Task not found")
    return task

@router.patch("/{task_id}", response_model=TaskRead)
def update_task(project_id: uuid.UUID, task_id: uuid.UUID, payload: TaskUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(404, "Task not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(task, key, value)
    db.commit()
    db.refresh(task)
    return task

@router.delete("/{task_id}", status_code=204)
def delete_task(project_id: uuid.UUID, task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(404, "Task not found")
    db.delete(task)
    db.commit()

@router.post("/{task_id}/comments", response_model=CommentRead, status_code=201)
def add_comment(project_id: uuid.UUID, task_id: uuid.UUID, payload: CommentCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(404, "Task not found")
    comment = Comment(task_id=task_id, user_id=user.id, content=payload.content)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment

@router.get("/{task_id}/comments", response_model=list[CommentRead])
def list_comments(project_id: uuid.UUID, task_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_access(db, project_id, user)
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(404, "Task not found")
    return list(db.scalars(select(Comment).where(Comment.task_id == task_id).order_by(Comment.created_at)))
