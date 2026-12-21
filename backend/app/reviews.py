"""Human review of one immutable artwork version."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.artworks import lookup
from app.auth import Authenticated, auth_responses
from app.database import DatabaseSession
from app.extraction import service
from app.extraction.api import config
from app.models import ArtworkVersion, Profile, Review, Role, UserRole
from app.validation.api import current
from app.workflow import STAGES, advance, history, lock_artwork, record

router = APIRouter(
    prefix="/api/v1/artworks/{artwork_id}/versions/{version_id}/workflow",
    tags=["Review"],
    responses={
        **auth_responses,
        404: {"description": "Unknown resource"},
        409: {"description": "Stale decision or unmet review requirements"},
    },
)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    cursor: UUID
    report_id: UUID | None
    comment: str = Field(default="", max_length=1500)
    acknowledged: StrictBool = False

    @model_validator(mode="after")
    def rationale(self):
        if (isinstance(self, Rejection) or self.acknowledged) and not any(
            c.isalnum() for c in self.comment
        ):
            raise ValueError("Explain the decision")
        if "\x00" in self.comment:
            raise ValueError("Invalid comment")
        return self


class Rejection(Decision):
    comment: str = Field(min_length=1, max_length=1500)


class Event(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    action: str
    prior: str | None
    resulting: str
    actor_id: UUID | None
    actor_name: str | None
    actor_role: Role | None
    report_id: UUID | None
    comment: str
    acknowledged: bool
    occurred_at: datetime
    started_at: datetime | None = None
    duration_ms: int | None = None


class Workflow(BaseModel):
    artwork_id: UUID
    version_id: UUID
    cursor: UUID
    state: str
    stages: tuple[Role, ...] = STAGES
    responsible: Role | None
    events: list[Event]
    pending_since: datetime | None
    elapsed_ms: int | None
    total_ms: int | None
    printable_version_id: UUID | None
    report_id: UUID | None
    block: str | None
    needs_note: bool
    can_approve: bool
    can_reject: bool


def millis(start, end):
    return max(0, int((end - start).total_seconds() * 1000))


def evidence(db, version):
    run = service.current(db, version.id, config().gemini_model)
    saved = None
    if run and run.status in ("partial", "success"):
        saved = current(db, version.artwork_id, version.id, run.id)
    return evidence_state(run, saved)


def evidence_state(run, saved):
    if not run or run.status not in ("partial", "success"):
        return None, "Complete extraction and packaging checks first."
    if run.status != "success":
        return saved, "Incomplete evidence. Retry extraction."
    if not saved:
        return None, "Run packaging checks for the current evidence."
    return saved, None


def inspect_review(db: Session, version: ArtworkVersion, user_id: UUID, role: Role):
    review = db.get(Review, version.id)
    return review_view(
        version,
        user_id,
        role,
        review,
        timeline(history(db, version.id)),
        evidence(db, version),
        datetime.now(UTC),
    )


def timeline(rows) -> list[Event]:
    events = []
    for row in rows:
        event = Event.model_validate(row)
        # PostgreSQL can return a session offset. SQLite loses timezone metadata.
        stamp = event.occurred_at
        event.occurred_at = (
            stamp.astimezone(UTC) if stamp.tzinfo else stamp.replace(tzinfo=UTC)
        )
        if events and event.prior in STAGES:
            event.started_at = events[-1].occurred_at
            event.duration_ms = millis(event.started_at, event.occurred_at)
        events.append(event)
    return events


def review_view(version, user_id, role, review, events, check, now) -> Workflow:
    if not review or review.artwork_id != version.artwork_id:
        raise HTTPException(409, "Review unavailable")
    state = review.state
    if not events or events[-1].resulting != state:
        raise HTTPException(409, "Refresh review history")
    pending = state in STAGES
    responsible = state if pending else Role.DESIGNER if state == "rejected" else None
    can_act = pending and role == state
    start = events[-1].occurred_at if pending else None
    end = next((e.occurred_at for e in events if e.resulting not in STAGES), now)
    saved, block = check
    report_id = saved.id if saved else None
    needs_note = False
    if saved:
        needs_note = saved.report.outcome != "no_findings"
        if saved.report.outcome == "issues" and state != Role.DESIGN_LEAD:
            block = "Confirmed issues require a corrected version."
    approvals = [e for e in events if e.action == "approved"]
    if any(e.report_id != report_id for e in approvals):
        block = "Evidence changed. Submit a new version for fresh approvals."
    expected = STAGES.index(state) if pending else len(STAGES)
    if (pending or state == "ready") and [e.prior for e in approvals] != list(
        STAGES[:expected]
    ):
        raise HTTPException(409, "Incomplete review history")
    return Workflow(
        artwork_id=version.artwork_id,
        version_id=version.id,
        state=state,
        cursor=events[-1].id,
        events=events,
        responsible=responsible,
        pending_since=start,
        elapsed_ms=millis(start, now) if start else None,
        total_ms=millis(events[0].occurred_at, end)
        if events[0].resulting in STAGES
        else None,
        printable_version_id=version.id if state == "ready" and not block else None,
        report_id=report_id,
        block=block,
        needs_note=needs_note,
        can_approve=can_act and not block and user_id != version.uploader_id,
        can_reject=can_act,
    )


@router.get("")
def workflow(
    artwork_id: UUID,
    version_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    response: Response,
) -> Workflow:
    """Responsibility, allowed actions, print eligibility and timed audit trail."""
    response.headers["Cache-Control"] = "private, no-store"
    return inspect_review(
        session, lookup(session, artwork_id, version_id), user.user_id, user.role
    )


def decide(artwork_id, version_id, user, session, body, approve):
    engine = session.get_bind()
    session.close()
    try:
        with Session(engine) as db, db.begin():
            trusted = db.execute(
                select(Profile, UserRole.role)
                .join(UserRole)
                .where(Profile.user_id == user.user_id, Profile.active.is_(True))
                .with_for_update()
            ).one_or_none()
            if not trusted:
                raise HTTPException(403, "Access denied")
            actor, role = trusted
            lock_artwork(db, artwork_id)
            version = db.scalar(
                select(ArtworkVersion)
                .where(
                    ArtworkVersion.artwork_id == artwork_id,
                    ArtworkVersion.id == version_id,
                )
                .with_for_update()
            )
            if not version:
                raise HTTPException(404, "Version not found")
            latest = db.scalar(
                select(ArtworkVersion.id)
                .where(ArtworkVersion.artwork_id == artwork_id)
                .order_by(ArtworkVersion.version_number.desc())
                .limit(1)
            )
            if latest != version_id:
                raise HTTPException(409, "Version superseded")
            # Keep the catalogue stable while checking the exact reviewed snapshot.
            if db.get_bind().dialect.name == "postgresql":
                db.execute(
                    text(
                        "LOCK TABLE packproof.products, packproof.product_ingredients, "
                        "packproof.approved_claims IN SHARE MODE"
                    )
                )
            view = inspect_review(db, version, user.user_id, role)
            if body.cursor != view.cursor or body.report_id != view.report_id:
                raise HTTPException(409, "Stale review. Refresh the evidence.")
            target = advance(
                view.state, role, user.user_id, version.uploader_id, approve
            )
            if approve and view.block:
                raise HTTPException(409, view.block)
            if approve and view.needs_note and not body.acknowledged:
                raise HTTPException(422, "Acknowledge findings and explain your review")
            record(
                db,
                db.get(Review, version_id),
                actor,
                role,
                "approved" if approve else "rejected",
                target,
                body.comment,
                view.report_id,
                approve and body.acknowledged,
                expected_cursor=view.cursor,
            )
            return inspect_review(db, version, user.user_id, role)
    except IntegrityError:
        raise HTTPException(409, "Review already changed") from None


@router.post("/approve")
def approve(
    artwork_id: UUID,
    version_id: UUID,
    body: Decision,
    user: Authenticated,
    session: DatabaseSession,
) -> Workflow:
    """Sign the reviewed report. Only the fifth approval authorizes print."""
    return decide(artwork_id, version_id, user, session, body, True)


@router.post("/reject")
def reject(
    artwork_id: UUID,
    version_id: UUID,
    body: Rejection,
    user: Authenticated,
    session: DatabaseSession,
) -> Workflow:
    """Close the current review and return it to design with a reason."""
    return decide(artwork_id, version_id, user, session, body, False)
