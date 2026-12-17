import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from task_manager.activity import record_project_activity
from task_manager.api.deps import get_current_user
from task_manager.db.session import get_db
from task_manager.models import Comment, Project, ProjectMembership, Task, User
from task_manager.models.task import TaskPriority, TaskStatus
from task_manager.models.project_membership import MembershipRole
from task_manager.schemas import CommentCreate, CommentRead, TaskCreate, TaskRead, TaskUpdate

router = APIRouter()


def check_access(db: Session, project_id: uuid.UUID, user: User) -> ProjectMembership | None:
    if not db.get(Project, project_id):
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


def validate_assignee(
    db: Session, project_id: uuid.UUID, assigned_to: uuid.UUID | None
) -> None:
    if assigned_to is None:
        return
    membership = db.scalar(
        select(ProjectMembership.id)
        .join(User, User.id == ProjectMembership.user_id)
        .where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == assigned_to,
            User.is_active.is_(True),
        )
    )
    if not membership:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Assignee must be an active member of this project",
        )


def get_task_or_404(db: Session, project_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = db.get(Task, task_id)
    if not task or task.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(
    project_id: uuid.UUID,
    payload: TaskCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_access(db, project_id, user)
    validate_assignee(db, project_id, payload.assigned_to)
    task = Task(project_id=project_id, created_by=user.id, **payload.model_dump())
    db.add(task)
    db.flush()
    record_project_activity(
        db, project_id, user.id, "task.created", "Task", task.id,
        {"title": task.title, "status": task.status.value, "priority": task.priority.value},
    )
    db.commit()
    db.refresh(task)
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    project_id: uuid.UUID,
    task_status: TaskStatus | None = Query(default=None, alias="status"),
    priority: TaskPriority | None = None,
    assigned_to: uuid.UUID | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_access(db, project_id, user)
    stmt = select(Task).where(Task.project_id == project_id)
    if task_status:
        stmt = stmt.where(Task.status == task_status)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    if assigned_to:
        stmt = stmt.where(Task.assigned_to == assigned_to)
    stmt = stmt.order_by(Task.created_at.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt))


@router.get("/{task_id}", response_model=TaskRead)
def get_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_access(db, project_id, user)
    return get_task_or_404(db, project_id, task_id)


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_access(db, project_id, user)
    task = get_task_or_404(db, project_id, task_id)
    changes = payload.model_dump(exclude_unset=True)
    if "assigned_to" in changes:
        validate_assignee(db, project_id, changes["assigned_to"])
    for key, value in changes.items():
        setattr(task, key, value)
    if changes:
        record_project_activity(
            db, project_id, user.id, "task.updated", "Task", task.id,
            {"fields": sorted(changes.keys())},
        )
    db.commit()
    db.refresh(task)
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = check_access(db, project_id, user)
    if user.role.value != "admin" and (
        membership is None or membership.role != MembershipRole.owner
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Project owner access required")
    task = get_task_or_404(db, project_id, task_id)
    db.delete(task)
    record_project_activity(
        db, project_id, user.id, "task.deleted", "Task", task_id,
        {"title": task.title},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{task_id}/comments",
    response_model=CommentRead,
    status_code=status.HTTP_201_CREATED,
)
def add_comment(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: CommentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_access(db, project_id, user)
    get_task_or_404(db, project_id, task_id)
    comment = Comment(task_id=task_id, user_id=user.id, content=payload.content)
    db.add(comment)
    db.flush()
    record_project_activity(
        db, project_id, user.id, "task.comment_added", "Comment", comment.id,
        {"task_id": str(task_id)},
    )
    db.commit()
    db.refresh(comment)
    return comment


@router.get("/{task_id}/comments", response_model=list[CommentRead])
def list_comments(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_access(db, project_id, user)
    get_task_or_404(db, project_id, task_id)
    stmt = (
        select(Comment)
        .where(Comment.task_id == task_id)
        .order_by(Comment.created_at)
        .offset(skip)
        .limit(limit)
    )
    return list(db.scalars(stmt))


@router.delete(
    "/{task_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_comment(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    comment_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    membership = check_access(db, project_id, user)
    get_task_or_404(db, project_id, task_id)
    comment = db.get(Comment, comment_id)
    if not comment or comment.task_id != task_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found")
    is_owner = membership is not None and membership.role == MembershipRole.owner
    if comment.user_id != user.id and user.role.value != "admin" and not is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot delete this comment")
    db.delete(comment)
    record_project_activity(
        db, project_id, user.id, "task.comment_deleted", "Comment", comment_id,
        {"task_id": str(task_id)},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
