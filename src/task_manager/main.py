from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from task_manager.core.config import settings
from task_manager.api.v1.router import api_router

limiter = Limiter(key_func=get_remote_address, default_limits=[f"{settings.rate_limit_per_minute}/minute"])

def create_application() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="1.0.0", description="Task management REST API", docs_url="/docs", redoc_url="/redoc")
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok"}
    return app

app = create_application()
