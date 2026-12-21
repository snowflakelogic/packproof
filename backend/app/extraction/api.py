from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_settings import SettingsError
from sqlalchemy import select

from app.artworks import Designer, lookup
from app.auth import Authenticated, auth_responses
from app.database import DatabaseSession
from app.extraction import service
from app.extraction.service import Result, Run
from app.models import ExtractionRun
from app.settings import ExtractionSettings
from app.storage import PrivateStorage

router = APIRouter(
    prefix="/api/v1/artworks/{artwork_id}/versions/{version_id}/extraction",
    tags=["Extraction"],
    responses={
        **auth_responses,
        404: {"description": "Unknown version or run"},
        409: {"description": "Ineligible retry or result unavailable"},
    },
)


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_fictional: Literal[True]


class Retry(Start):
    run_id: UUID


class RunResult(BaseModel):
    run: Run
    result: Result


def config():
    try:
        return ExtractionSettings()
    except SettingsError, ValidationError:
        raise HTTPException(503, "Extraction configuration unavailable") from None


def schedule(
    artwork_id, version_id, session, user, storage, tasks, response, retry=None
):
    lookup(session, artwork_id, version_id)
    engine = session.get_bind()
    session.close()
    settings = config()
    run, created = service.reserve(
        engine, version_id, user.user_id, settings.gemini_model, retry
    )
    if created:
        tasks.add_task(service.process, engine, run, storage, settings)
    else:
        response.status_code = 200
    return run


@router.post("", status_code=202, responses={200: {"model": Run}})
def start(
    artwork_id: UUID,
    version_id: UUID,
    body: Start,
    user: Designer,
    session: DatabaseSession,
    storage: PrivateStorage,
    tasks: BackgroundTasks,
    response: Response,
) -> Run:
    """Analyze a fictional challenge pack once per version and configuration."""
    return schedule(artwork_id, version_id, session, user, storage, tasks, response)


@router.post("/retry", status_code=202)
def retry(
    artwork_id: UUID,
    version_id: UUID,
    body: Retry,
    user: Designer,
    session: DatabaseSession,
    storage: PrivateStorage,
    tasks: BackgroundTasks,
    response: Response,
) -> Run:
    """Explicit retry for the latest partial, failed or interrupted attempt."""
    return schedule(
        artwork_id, version_id, session, user, storage, tasks, response, body.run_id
    )


@router.get("")
def status(
    artwork_id: UUID,
    version_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
) -> Run | None:
    """Return null before the first request for this version and configuration."""
    lookup(session, artwork_id, version_id)
    response.headers["Cache-Control"] = "private, no-store"
    run = service.current(session, version_id, config().gemini_model)
    if run and run.stale:
        return run.model_copy(update={"status": "failed", "error": "interrupted"})
    return run


@router.get("/result")
def result(
    artwork_id: UUID,
    version_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
    run_id: UUID,
) -> RunResult:
    """Read a specific completed result, including retained partial evidence."""
    lookup(session, artwork_id, version_id)
    row = session.scalar(
        select(ExtractionRun).where(
            ExtractionRun.version_id == version_id, ExtractionRun.id == run_id
        )
    )
    if not row:
        raise HTTPException(404, "Unknown run")
    if row.status not in ("success", "partial"):
        raise HTTPException(409, "Result unavailable")
    response.headers["Cache-Control"] = "private, no-store"
    return RunResult(
        run=Run.model_validate(row), result=Result.model_validate(row.result)
    )
