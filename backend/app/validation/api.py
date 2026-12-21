"""Check saved evidence locally. No model calls or workflow transitions."""

import json
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.artworks import lookup
from app.auth import Authenticated, auth_responses
from app.catalog import ProductDetail, product_details
from app.database import DatabaseSession
from app.extraction.service import Result
from app.models import Artwork, ExtractionRun, Product, ValidationRecord
from app.validation.engine import validate
from app.validation.report import ENGINE, Report

router = APIRouter(
    prefix="/api/v1/artworks/{artwork_id}/versions/{version_id}/validation",
    tags=["Validation"],
    responses={
        **auth_responses,
        404: {"description": "Unknown version, run or check"},
        409: {"description": "Evidence unavailable"},
    },
)


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID


class SavedReport(BaseModel):
    id: UUID
    version_id: UUID
    run_id: UUID
    created_at: datetime
    report: Report


def saved(row: ValidationRecord, version_id: UUID) -> SavedReport:
    return SavedReport(
        id=row.id,
        run_id=row.run_id,
        version_id=version_id,
        created_at=row.created_at,
        report=Report.model_validate(row.report),
    )


def catalog_digest(details: list[ProductDetail], selected: str) -> str:
    inputs = [selected, [p.model_dump(mode="json") for p in details]]
    return sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def current(
    session: Session,
    artwork_id: UUID,
    version_id: UUID,
    run_id: UUID,
    user_id: UUID | None = None,
):
    version = lookup(session, artwork_id, version_id)
    run = session.scalar(
        select(ExtractionRun).where(
            ExtractionRun.version_id == version_id, ExtractionRun.id == run_id
        )
    )
    if not run:
        raise HTTPException(404, "Unknown run")
    if run.status not in ("success", "partial") or version.sha256 != run.image_hash:
        raise HTTPException(409, "Evidence unavailable")
    products = session.scalars(product_details().order_by(Product.product_code)).all()
    selected = session.scalar(
        select(Product.product_code).join(Artwork).where(Artwork.id == artwork_id)
    )
    if not selected:
        raise HTTPException(409, "Catalogue unavailable")
    details = [ProductDetail.model_validate(p) for p in products]
    digest = catalog_digest(details, selected)
    key = dict(run_id=run_id, engine=ENGINE, catalog_sha256=digest)
    query = select(ValidationRecord).filter_by(**key)
    previous = session.scalar(query)
    if previous:
        return saved(previous, version_id)
    if user_id is None:
        return None
    try:
        source = Result.model_validate(run.result)
    except ValidationError:
        raise HTTPException(409, "Evidence unavailable") from None
    engine = session.get_bind()
    session.close()
    result = validate(source, details, selected)
    with Session(engine, expire_on_commit=False) as writer:
        record = ValidationRecord(
            **key, checked_by=user_id, report=result.model_dump(mode="json")
        )
        writer.add(record)
        try:
            writer.commit()
        except IntegrityError:
            writer.rollback()
            # Concurrent clients may have evaluated the same immutable inputs.
            existing = writer.scalar(query)
            if not existing:
                raise
            record = existing
        return saved(record, version_id)


@router.get("")
def status(
    artwork_id: UUID,
    version_id: UUID,
    run_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
) -> SavedReport | None:
    """Read the current check, or null if the catalogue or rule version changed."""
    response.headers["Cache-Control"] = "private, no-store"
    return current(session, artwork_id, version_id, run_id)


@router.post("")
def check(
    artwork_id: UUID,
    version_id: UUID,
    body: CheckRequest,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
) -> SavedReport:
    """Run or reuse deterministic checks on one completed extraction."""
    response.headers["Cache-Control"] = "private, no-store"
    return current(session, artwork_id, version_id, body.run_id, user.user_id)


@router.get("/{report_id}")
def history(
    artwork_id: UUID,
    version_id: UUID,
    report_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
) -> SavedReport:
    """Read an earlier snapshot even after a catalogue revision."""
    lookup(session, artwork_id, version_id)
    row = session.scalar(
        select(ValidationRecord)
        .join(ExtractionRun)
        .where(ValidationRecord.id == report_id, ExtractionRun.version_id == version_id)
    )
    if not row:
        raise HTTPException(404, "Unknown check")
    response.headers["Cache-Control"] = "private, no-store"
    return saved(row, version_id)
