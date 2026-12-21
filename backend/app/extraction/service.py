"""Short database transactions around a bounded, in-process extraction task."""

import logging
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import BoundedSemaphore
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.extraction.evidence import Reading, reconcile
from app.extraction.gemini import ProviderFailure, Transcript, transcribe
from app.extraction.ocr import OCR, recognize
from app.models import ArtworkVersion, ExtractionRun
from app.settings import ExtractionSettings
from app.storage import Storage

# Bump for any OCR, schema, prompt or reconciliation change.
PIPELINE = "hybrid-1"
LEASE = timedelta(minutes=5)
slots = BoundedSemaphore(1)
logger = logging.getLogger(__name__)


class Result(BaseModel):
    ocr: OCR
    transcript: Transcript | None
    fields: list[Reading]
    tokens: int | None


class Run(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    version_id: UUID
    status: Literal["running", "success", "partial", "failed"]
    model: str
    pipeline: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    error: str | None

    @property
    def started_utc(self):
        # SQLite strips offsets. PostgreSQL may return a non-UTC session offset.
        stamp = self.started_at
        return stamp.astimezone(UTC) if stamp.tzinfo else stamp.replace(tzinfo=UTC)

    @property
    def stale(self):
        return self.status == "running" and datetime.now(UTC) - self.started_utc > LEASE


def current(session: Session, version_id: UUID, model: str) -> Run | None:
    row = session.scalar(
        select(ExtractionRun)
        .where(
            ExtractionRun.version_id == version_id,
            ExtractionRun.pipeline == PIPELINE,
            ExtractionRun.model == model,
        )
        .order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc())
        .limit(1)
    )
    return Run.model_validate(row) if row else None


def finish(engine: Engine, run: Run, error: str | None, result: Result | None):
    now = datetime.now(UTC)
    elapsed = now - run.started_utc
    status = "failed" if result is None else "partial" if error else "success"
    with Session(engine) as db, db.begin():
        db.execute(
            update(ExtractionRun)
            .where(ExtractionRun.id == run.id, ExtractionRun.status == "running")
            .values(
                status=status,
                error=error,
                finished_at=now,
                duration_ms=max(0, int(elapsed.total_seconds() * 1000)),
                result=result.model_dump(mode="json") if result else None,
            )
        )


def reserve(
    engine: Engine, version_id: UUID, actor: UUID, model: str, retry: UUID | None
):
    try:
        with Session(engine) as db, db.begin():
            version = db.scalar(
                select(ArtworkVersion)
                .where(ArtworkVersion.id == version_id)
                .with_for_update()
            )
            if not version:
                raise HTTPException(404, "Version not found")
            previous = current(db, version_id, model)
            now = datetime.now(UTC)
            # Release old leases even after a model or pipeline change.
            db.execute(
                update(ExtractionRun)
                .where(
                    ExtractionRun.version_id == version_id,
                    ExtractionRun.status == "running",
                    ExtractionRun.started_at < now - LEASE,
                )
                .values(
                    status="failed",
                    error="interrupted",
                    finished_at=now,
                    duration_ms=int(LEASE.total_seconds() * 1000),
                )
            )
            if retry:
                if (
                    not previous
                    or previous.id != retry
                    or (
                        previous.status not in ("failed", "partial")
                        and not previous.stale
                    )
                ):
                    raise HTTPException(409, "Run is not eligible for retry")
            elif previous:
                if previous.status in ("failed", "partial") or previous.stale:
                    raise HTTPException(409, "Use retry for an incomplete run")
                return previous, False
            row = ExtractionRun(
                version_id=version.id,
                requested_by=actor,
                image_hash=version.sha256,
                pipeline=PIPELINE,
                model=model,
                status="running",
                started_at=now,
            )
            db.add(row)
            db.flush()
            return Run.model_validate(row), True
    except IntegrityError:
        raise HTTPException(409, "Extraction already reserved") from None


def extract(data: bytes, mime: str, digest: str, settings: ExtractionSettings):
    if sha256(data).hexdigest() != digest:
        raise ProviderFailure("integrity")
    try:
        ocr = recognize(data, settings)
    except Exception:
        raise ProviderFailure("ocr") from None
    error = None
    try:
        transcript, tokens = transcribe(data, mime, settings)
    except ProviderFailure as exc:
        if not ocr.lines:
            raise
        transcript, tokens, error = None, None, str(exc)
    if not ocr.lines:
        error = "empty_ocr"
    return Result(
        ocr=ocr, transcript=transcript, fields=reconcile(ocr, transcript), tokens=tokens
    ), error


def process(engine: Engine, run: Run, storage: Storage, settings: ExtractionSettings):
    error = "busy"
    result = None
    if slots.acquire(timeout=30):
        try:
            with Session(engine) as db:
                version = db.get(ArtworkVersion, run.version_id)
                path, mime, digest = (
                    version.object_path,
                    version.mime_type,
                    version.sha256,
                )
            data = storage.download(path)
            result, error = extract(data, mime, digest, settings)
        except HTTPException:
            error = "storage"
        except ProviderFailure as failure:
            error = str(failure)
        except Exception:
            error = "processing"
        finally:
            slots.release()
    try:
        finish(engine, run, error, result)
    except SQLAlchemyError:
        # A lost acknowledgement may represent a committed result. The conditional
        # update makes this second attempt safe even in that case.
        try:
            finish(engine, run, error, result)
        except SQLAlchemyError:
            logger.error("Extraction persistence unavailable for run %s", run.id)
