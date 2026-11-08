"""FastAPI application skeleton: liveness endpoint only (planning endpoints arrive in later phases)."""
from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from app.config import Settings, get_settings


class Health(BaseModel):
    status: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="BharatVoyage")

    @app.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok")

    return app


app = create_app()
