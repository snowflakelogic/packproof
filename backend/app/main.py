from typing import Literal

from fastapi import FastAPI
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
from app.validation.api import router as validation_router

app = FastAPI(title="PackProof API", version="0.1.0")
app.include_router(router)
app.include_router(auth_router)
app.include_router(artwork_router)
app.include_router(extraction_router)
app.include_router(validation_router)
app.include_router(review_router)
app.include_router(report_router)
app.include_router(dashboard_router)


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/health", tags=["Health"])
async def health() -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse(status="ok")


@app.get("/health/db", tags=["Health"], responses=unavailable)
def database_health(session: DatabaseSession) -> HealthResponse:
    """Verify a database round trip without disclosing connection details."""
    session.execute(select(1)).scalar_one()
    return HealthResponse(status="ok")
