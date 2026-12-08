"""FastAPI entrypoint for CaseLens."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import alerts, audit, auth, cases, health, meta
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="CaseLens API",
        version="0.1.0",
        description="AI-assisted AML investigation: the AI drafts, the human decides.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for r in (health.router, auth.router, alerts.router, cases.router, audit.router, meta.router):
        app.include_router(r, prefix="/api")
    return app


app = create_app()
