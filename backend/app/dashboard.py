"""Read-only aggregate over latest versions and recorded human decisions."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reviews
from app.auth import Authenticated, auth_responses
from app.catalog import ProductDetail, product_details
from app.database import DatabaseSession
from app.extraction.service import PIPELINE, Run
from app.models import (
    Artwork,
    ArtworkVersion,
    ExtractionRun,
    Product,
    Review,
    ReviewEvent,
    Role,
    ValidationRecord,
)
from app.reports import manual_items
from app.validation.api import catalog_digest, saved
from app.validation.report import ENGINE
from app.workflow import STAGES

router = APIRouter(
    tags=["Reports"],
    responses={
        **auth_responses,
        409: {"description": "Refresh inconsistent review history"},
    },
)


class Item(BaseModel):
    artwork_id: UUID
    version_id: UUID
    version_number: int
    filename: str
    product_code: str
    product_name: str
    state: str
    responsible: Role | None
    mine: bool
    printable_version_id: UUID | None
    pending_ms: int | None
    total_ms: int | None
    activity: datetime
    extraction: str | None
    checked: bool
    confirmed: int | None
    manual: int | None


class Stage(BaseModel):
    role: Role
    pending: int
    longest_pending_ms: int | None
    completed: int
    rejected: int
    average_ms: int | None
    longest_completed_ms: int | None


class Dashboard(BaseModel):
    as_of: datetime
    artworks: int
    versions: int
    pending: int
    returned: int
    printable: int
    awaiting_checks: int
    with_issues: int
    no_confirmed: int
    with_manual: int
    by_type: dict[str, int]
    by_category: dict[str, int]
    stages: list[Stage]
    items: list[Item]


def latest_versions(db: Session):
    v = ArtworkVersion
    counts = (
        select(
            v.artwork_id,
            func.max(v.version_number).label("latest"),
            func.count().label("versions"),
        )
        .group_by(v.artwork_id)
        .subquery()
    )
    return db.execute(
        select(v, Review, Product.product_code, Product.product_name, counts.c.versions)
        .join(
            counts,
            (v.artwork_id == counts.c.artwork_id)
            & (v.version_number == counts.c.latest),
        )
        .join(Artwork, Artwork.id == v.artwork_id)
        .join(Product, Product.id == Artwork.product_id)
        .outerjoin(Review, Review.version_id == v.id)
        .order_by(v.artwork_id)
    ).all()


def active_checks(db: Session, versions):
    if not versions:
        return {}, {}
    model = reviews.config().gemini_model
    r = ExtractionRun
    ranking = (
        select(
            r.id,
            func.row_number()
            .over(
                partition_by=r.version_id, order_by=(r.started_at.desc(), r.id.desc())
            )
            .label("position"),
        )
        .where(
            r.pipeline == PIPELINE,
            r.model == model,
            r.version_id.in_([v.id for v, *_ in versions]),
        )
        .subquery()
    )
    runs = {
        row.version_id: row
        for row in db.scalars(
            select(r).join(ranking, ranking.c.id == r.id).where(ranking.c.position == 1)
        )
    }
    if not runs:
        return runs, {}
    products = db.scalars(product_details().order_by(Product.product_code))
    details = [ProductDetail.model_validate(p) for p in products]
    digests = {
        code: catalog_digest(details, code)
        for code in {row.product_code for row in versions}
    }
    records = db.scalars(
        select(ValidationRecord).where(
            ValidationRecord.engine == ENGINE,
            ValidationRecord.run_id.in_([run.id for run in runs.values()]),
            ValidationRecord.catalog_sha256.in_(digests.values()),
        )
    )
    checks = {(row.run_id, row.catalog_sha256): row for row in records}
    result = {}
    for v, _, code, _, _ in versions:
        run = runs.get(v.id)
        if (
            run
            and run.image_hash == v.sha256
            and (row := checks.get((run.id, digests[code])))
        ):
            result[v.id] = saved(row, v.id)
    return runs, result


def stages(timelines, items):
    completed = defaultdict(list)
    for events in timelines.values():
        for e in events:
            if e.action in ("approved", "rejected"):
                completed[e.prior].append(e)
    for role in STAGES:
        waiting = [
            i.pending_ms for i in items if i.state == role and i.pending_ms is not None
        ]
        decisions = completed[role]
        times = [e.duration_ms for e in decisions if e.duration_ms is not None]
        yield Stage(
            role=role,
            pending=sum(i.state == role for i in items),
            longest_pending_ms=max(waiting, default=None),
            completed=len(decisions),
            rejected=sum(e.action == "rejected" for e in decisions),
            average_ms=round(sum(times) / len(times)) if times else None,
            longest_completed_ms=max(times, default=None),
        )


def utc(stamp):
    return stamp.astimezone(UTC) if stamp.tzinfo else stamp.replace(tzinfo=UTC)


@router.get("/api/v1/dashboard")
def dashboard(
    user: Authenticated, session: DatabaseSession, response: Response
) -> Dashboard:
    """Latest queues and checks, plus stage decisions across all versions."""
    response.headers["Cache-Control"] = "private, no-store"
    versions = latest_versions(session)
    runs, checks = active_checks(session, versions)
    groups = defaultdict(list)
    for event in session.scalars(
        select(ReviewEvent).order_by(ReviewEvent.version_id, ReviewEvent.ordinal)
    ):
        groups[event.version_id].append(event)
    timelines = {key: reviews.timeline(rows) for key, rows in groups.items()}
    now = datetime.now(UTC)
    items = []
    codes = Counter()
    categories = Counter()
    for v, review, code, name, _ in versions:
        run = runs.get(v.id)
        check, block = reviews.evidence_state(run, checks.get(v.id))
        view = reviews.review_view(
            v,
            user.user_id,
            user.role,
            review,
            timelines.get(v.id, []),
            (check, block),
            now,
        )
        activity = [utc(v.uploaded_at), view.events[-1].occurred_at]
        if run:
            activity.append(utc(run.finished_at or run.started_at))
        if check:
            activity.append(utc(check.created_at))
        confirmed = manual = None
        if check and not block:
            issues = [f for f in check.report.findings if f.level == "issue"]
            codes.update(f.code for f in issues)
            categories.update(f.rule.split(".")[0] for f in issues)
            confirmed = len(issues)
            manual = len(manual_items(check.report))
        items.append(
            Item(
                artwork_id=v.artwork_id,
                version_id=v.id,
                version_number=v.version_number,
                filename=v.original_filename,
                product_code=code,
                product_name=name,
                state=view.state,
                responsible=view.responsible,
                mine=view.can_reject,
                printable_version_id=view.printable_version_id,
                pending_ms=view.elapsed_ms,
                total_ms=view.total_ms,
                activity=max(activity),
                extraction=("failed" if Run.model_validate(run).stale else run.status)
                if run
                else None,
                checked=confirmed is not None,
                confirmed=confirmed,
                manual=manual,
            )
        )
    return Dashboard(
        as_of=now,
        artworks=len(items),
        versions=sum(r.versions for r in versions),
        pending=sum(i.state in STAGES for i in items),
        returned=sum(i.state == "rejected" for i in items),
        printable=sum(i.printable_version_id is not None for i in items),
        awaiting_checks=sum(not i.checked for i in items),
        with_issues=sum(bool(i.confirmed) for i in items),
        no_confirmed=sum(i.confirmed == 0 for i in items),
        with_manual=sum(bool(i.manual) for i in items),
        by_type=dict(sorted(codes.items())),
        by_category=dict(sorted(categories.items())),
        stages=list(stages(timelines, items)),
        items=sorted(items, key=lambda i: i.activity, reverse=True),
    )
