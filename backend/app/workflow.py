"""Rule 4 human decisions. No automated path to print readiness."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Artwork, ArtworkVersion, Profile, Review, ReviewEvent, Role

STAGES = (
    Role.DESIGN_LEAD,
    Role.BRAND_MANAGER,
    Role.REGULATORY,
    Role.QUALITY,
    Role.PRINT_VENDOR,
)


def advance(state: str, role: Role, actor: UUID, uploader: UUID, approve: bool) -> str:
    if state not in STAGES:
        raise HTTPException(409, "Review closed")
    if role != state or (approve and actor == uploader):
        raise HTTPException(403, "Action unavailable for this reviewer")
    if not approve:
        return "rejected"
    return (*STAGES, "ready")[STAGES.index(role) + 1]


def lock_artwork(db: Session, artwork_id: UUID):
    if not db.scalar(
        select(Artwork.id).where(Artwork.id == artwork_id).with_for_update()
    ):
        raise HTTPException(404, "Artwork not found")


def history(db: Session, version_id: UUID):
    return list(
        db.scalars(
            select(ReviewEvent)
            .where(ReviewEvent.version_id == version_id)
            .order_by(ReviewEvent.ordinal)
        )
    )


def record(
    db: Session,
    review: Review,
    actor: Profile,
    role: Role,
    action: str,
    resulting: str,
    comment: str,
    report_id: UUID | None = None,
    acknowledged=False,
    *,
    expected_cursor: UUID | None = None,
):
    events = history(db, review.version_id)
    if expected_cursor is not None and (
        not events or events[-1].id != expected_cursor or review.state != role
    ):
        raise HTTPException(409, "Review already changed")
    prior = events[-1].resulting if events else None
    if events and prior != review.state:
        raise HTTPException(409, "Review state changed")
    review.state = resulting
    db.add(
        ReviewEvent(
            version_id=review.version_id,
            ordinal=len(events) + 1,
            prior=prior,
            resulting=resulting,
            action=action,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=role,
            comment=comment,
            report_id=report_id,
            acknowledged=acknowledged,
            occurred_at=datetime.now(UTC),
        )
    )
    db.flush()


def submit(db: Session, version: ArtworkVersion, actor: Profile):
    if version.version_number > 1:
        previous = db.scalar(
            select(Review)
            .join(ArtworkVersion)
            .where(
                Review.artwork_id == version.artwork_id,
                ArtworkVersion.version_number == version.version_number - 1,
            )
        )
        if not previous or previous.state == "superseded":
            raise HTTPException(409, "Version changed")
        record(
            db,
            previous,
            actor,
            Role.DESIGNER,
            "superseded",
            "superseded",
            f"Replaced by version {version.version_number}",
        )
    review = Review(
        version_id=version.id, artwork_id=version.artwork_id, state=STAGES[0]
    )
    db.add(review)
    record(
        db,
        review,
        actor,
        Role.DESIGNER,
        "submitted",
        STAGES[0],
        f"Version {version.version_number} entered review",
    )
