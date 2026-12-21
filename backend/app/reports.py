"""Version-scoped reporting. Never initiate a check or change a decision."""

import csv
import io
import unicodedata
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select

from app.artworks import lookup
from app.auth import Authenticated, auth_responses
from app.database import DatabaseSession
from app.models import ExtractionRun, ValidationRecord
from app.reviews import evidence
from app.validation.api import saved
from app.validation.report import Finding, Report

router = APIRouter(
    prefix="/api/v1/artworks/{artwork_id}/versions/{version_id}/reports",
    tags=["Reports"],
    responses={
        **auth_responses,
        404: {"description": "Unknown artwork, version or report"},
    },
)


class Snapshot(BaseModel):
    id: UUID
    engine: str
    created_at: datetime
    extraction_status: str


def snapshots(version):
    return (
        select(ValidationRecord, ExtractionRun.status)
        .join(ExtractionRun)
        .where(
            ExtractionRun.version_id == version.id,
            ExtractionRun.image_hash == version.sha256,
        )
    )


@router.get("")
def reports(
    artwork_id: UUID,
    version_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
) -> list[Snapshot]:
    """List saved checks across all catalogue and engine versions, newest first."""
    version = lookup(session, artwork_id, version_id)
    response.headers["Cache-Control"] = "private, no-store"
    query = (
        snapshots(version)
        .with_only_columns(
            ValidationRecord.id,
            ValidationRecord.engine,
            ValidationRecord.created_at,
            ExtractionRun.status.label("extraction_status"),
            maintain_column_froms=True,
        )
        .order_by(ValidationRecord.created_at.desc(), ValidationRecord.id.desc())
    )
    return [Snapshot(**row) for row in session.execute(query).mappings()]


def describe(f: Finding) -> str:
    return f"Rule {f.rule} · {f.detail} Observed: {f.observed}. Expected: {f.expected}."


def manual_items(report: Report) -> list[str]:
    reviews = [f for f in report.findings if f.level == "review"]
    extra = set(report.uncertain_fields).difference(f.field for f in reviews)
    items = [f"{f.code} · {describe(f)}" for f in reviews]
    items.extend(f"Uncertain reading: {field}" for field in sorted(extra))
    if not items and (report.outcome == "review" or not report.match.matched_code):
        items.append("Verify product match and readings against the artwork.")
    return items


def safe_cell(value: str) -> str:
    # Quoting alone doesn't prevent spreadsheet evaluation. Keep original text.
    for c in unicodedata.normalize("NFKC", value):
        if c in "=+-@" or unicodedata.category(c) in {"Cc", "Cf"}:
            return "'" + value
        if not c.isspace():
            break
    return value


def render(artwork: str, report: Report) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("artwork", "error_type", "detail"))
    rows = [(f.code, describe(f)) for f in report.findings if f.level == "issue"]
    rows.extend(("MANUAL_REVIEW", text) for text in manual_items(report))
    if not rows:
        if report.outcome != "no_findings":
            raise HTTPException(409, "Incomplete check")
        rows.append(
            (
                "NONE",
                "No findings in this check. Human print authorization is separate.",
            )
        )
    for code, detail in rows:
        writer.writerow(map(safe_cell, (artwork, code, detail)))
    return output.getvalue().encode("utf-8")


class CsvResponse(Response):
    media_type = "text/csv"


@router.get(
    "/check.csv",
    response_class=CsvResponse,
    responses={
        409: {"description": "A completed extraction and saved check are required"}
    },
)
def download(
    artwork_id: UUID,
    version_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    report_id: UUID | None = None,
) -> Response:
    """Download the current check or a specific historical snapshot as UTF-8 CSV."""
    version = lookup(session, artwork_id, version_id)
    if report_id is None:
        check, block = evidence(session, version)
        if block or not check:
            raise HTTPException(409, "Complete extraction and checks before export")
    else:
        row = session.execute(
            snapshots(version).where(ValidationRecord.id == report_id)
        ).one_or_none()
        if not row:
            raise HTTPException(404, "Unknown report")
        if row.status != "success":
            raise HTTPException(409, "Incomplete extraction")
        check = saved(row[0], version.id)
    label = f"{version.original_filename} ({artwork_id} v{version.version_number})"
    filename = f"packproof-{artwork_id}-v{version.version_number}-{check.id}.csv"
    return CsvResponse(
        render(label, check.report),
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
