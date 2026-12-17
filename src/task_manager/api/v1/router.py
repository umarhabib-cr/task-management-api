from fastapi import APIRouter
from task_manager.api.v1.endpoints import admin, auth, collaboration, projects, tasks

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["authentication"])
api_router.include_router(admin.router, prefix="/admin", tags=["administration"])
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(collaboration.router, prefix="/projects", tags=["collaboration"])
api_router.include_router(tasks.router, prefix="/projects/{project_id}/tasks", tags=["tasks"])
