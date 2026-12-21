from typing import Literal

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select

from app.artworks import router as artwork_router
from app.auth import router as auth_router
from app.dashboard import router as dashboard_router
from app.database import DatabaseSession, unavailable
from app.extraction.api import router as extraction_router
from app.products import router
from app.reports import router as report_router
from app.reviews import router as review_router
from app.settings import WebSettings
from app.validation.api import router as validation_router


def create_app(settings: WebSettings) -> FastAPI:
    api = FastAPI(title="PackProof API", version="0.1.0")
    if settings.frontend_origin:
        api.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.frontend_origin],
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
            expose_headers=["Content-Disposition"],
            allow_credentials=False,
        )
    for resource in (
        router,
        auth_router,
        artwork_router,
        extraction_router,
        validation_router,
        review_router,
        report_router,
        dashboard_router,
        probes,
    ):
        api.include_router(resource)
    return api


class HealthResponse(BaseModel):
    status: Literal["ok"]


probes = APIRouter(tags=["Health"])


@probes.get("/api/health", include_in_schema=False)
@probes.get("/health")
async def health() -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse(status="ok")


@probes.get("/health/db", responses=unavailable)
def database_health(session: DatabaseSession) -> HealthResponse:
    """Verify a database round trip without disclosing connection details."""
    session.execute(select(1)).scalar_one()
    return HealthResponse(status="ok")


app = create_app(WebSettings())
