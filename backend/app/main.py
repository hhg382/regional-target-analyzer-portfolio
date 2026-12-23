from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from .config import get_settings
from .database import init_db
from .security_headers import SecurityHeadersMiddleware
from .services.analysis_repository import AnalysisRepository
from .services.operation_registry import operation_registry


def create_app() -> FastAPI:
    settings = get_settings()
    init_db()
    AnalysisRepository().mark_stale_running_interrupted()
    app = FastAPI(title=settings.app_name, version="0.1.1")
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[f"http://localhost:{settings.port}", f"http://127.0.0.1:{settings.port}"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.on_event("shutdown")
    async def _cancel_active_operations() -> None:
        await operation_registry.cancel_all()

    return app


app = create_app()
