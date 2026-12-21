"""Authenticated artwork library and append-only revision history."""

import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import AliasPath, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.auth import Authenticated, CurrentUser, auth_responses, require_roles
from app.database import DatabaseSession
from app.images import ArtworkRoute, decode_slot, inspect_image
from app.models import Artwork, ArtworkVersion, Product, Profile, Review, Role, UserRole
from app.storage import PREVIEW_SECONDS, PrivateStorage, Storage
from app.workflow import lock_artwork, submit

logger = logging.getLogger(__name__)
Designer = Annotated[CurrentUser, Depends(require_roles(Role.DESIGNER))]
router = APIRouter(
    prefix="/api/v1/artworks",
    tags=["Artworks"],
    route_class=ArtworkRoute,
    responses={**auth_responses, 404: {"description": "Resource not found"}},
)
upload_errors = {
    409: {"description": "Revision conflict"},
    413: {"description": "Image exceeds 10 MiB"},
    415: {"description": "Unsupported image type"},
    502: {"description": "Storage rejected upload"},
}


class Version(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    artwork_id: UUID
    version_number: int
    original_filename: str
    mime_type: str
    size_bytes: int
    width: int
    height: int
    sha256: str
    uploader_id: UUID
    uploader_name: str = Field(validation_alias=AliasPath("uploader", "display_name"))
    uploaded_at: datetime
    status: str


class Summary(BaseModel):
    id: UUID
    product_code: str
    product_name: str
    current_version: Version
    review_state: str


class Preview(BaseModel):
    url: str
    expires_in: int


def version_info(row: ArtworkVersion) -> Version:
    return Version.model_validate(row)


def conflict():
    return HTTPException(409, "A newer version exists. Refresh before uploading.")


def store_version(
    session: Session,
    storage: Storage,
    user: CurrentUser,
    file: UploadFile,
    artwork_id: UUID,
    number: int,
    product_id: int | None = None,
) -> Version:
    # Release the read-only identity lookup before CPU and network work.
    engine = session.get_bind()
    session.close()
    with decode_slot:
        image = inspect_image(file)
    version_id = uuid4()
    extension = "png" if image.mime == "image/png" else "jpg"
    path = f"{artwork_id}/{version_id}.{extension}"
    version = ArtworkVersion(
        id=version_id,
        artwork_id=artwork_id,
        version_number=number,
        original_filename=image.name,
        object_path=path,
        mime_type=image.mime,
        size_bytes=len(image.data),
        width=image.width,
        height=image.height,
        sha256=image.sha256,
        uploader_id=user.user_id,
    )
    try:
        storage.upload(path, image.data, image.mime)
    except HTTPException:
        logger.warning("Check upload outcome for version %s", version_id)
        raise

    committing = False
    try:
        with Session(engine) as writer:
            profile = writer.scalar(
                select(Profile)
                .join(UserRole)
                .where(
                    Profile.user_id == user.user_id,
                    Profile.active.is_(True),
                    UserRole.role == Role.DESIGNER,
                )
                .with_for_update()
            )
            if not profile:
                raise HTTPException(403, "Access denied")
            if product_id is not None:
                writer.add(Artwork(id=artwork_id, product_id=product_id))
                writer.flush()
            else:
                lock_artwork(writer, artwork_id)
            version.uploader = profile
            writer.add(version)
            # The unique (artwork, number) index arbitrates racing revisions.
            writer.flush()
            submit(writer, version, profile)
            result = version_info(version)
            committing = True
            writer.commit()
            return result
    except Exception as exc:
        if committing:
            # A lost commit acknowledgement can still mean durable evidence.
            logger.error("Check commit outcome for version %s", version_id)
        else:
            storage.discard(path)
        if isinstance(exc, IntegrityError) and number > 1:
            raise conflict() from None
        if isinstance(exc, SQLAlchemyError) or isinstance(exc, HTTPException):
            raise
        raise HTTPException(500, "Could not record upload") from None


@router.post("", status_code=201, responses=upload_errors)
def create_artwork(
    user: Designer,
    session: DatabaseSession,
    storage: PrivateStorage,
    product_code: Annotated[str, Form(min_length=1, max_length=64)],
    file: UploadFile,
) -> Version:
    """Create a product-linked artwork with its first PNG or JPEG."""
    product_id = session.scalar(
        select(Product.id).where(Product.product_code == product_code.strip().upper())
    )
    if product_id is None:
        raise HTTPException(404, "Product not found")
    return store_version(session, storage, user, file, uuid4(), 1, product_id)


@router.post("/{artwork_id}/versions", status_code=201, responses=upload_errors)
def revise(
    artwork_id: UUID,
    user: Designer,
    session: DatabaseSession,
    storage: PrivateStorage,
    base_version: Annotated[int, Form(ge=1)],
    file: UploadFile,
) -> Version:
    """Append a revision only if the supplied version is still current."""
    latest = session.scalar(
        select(func.max(ArtworkVersion.version_number)).where(
            ArtworkVersion.artwork_id == artwork_id
        )
    )
    if latest is None:
        raise HTTPException(404, "Artwork not found")
    if latest != base_version:
        raise conflict()
    return store_version(session, storage, user, file, artwork_id, latest + 1)


def summaries(session: Session, artwork_id: UUID | None = None) -> list[Summary]:
    latest = (
        select(
            ArtworkVersion.artwork_id,
            func.max(ArtworkVersion.version_number).label("number"),
        )
        .group_by(ArtworkVersion.artwork_id)
        .subquery()
    )
    query = (
        select(ArtworkVersion, Review.state)
        .join(Review)
        .join(
            latest,
            (ArtworkVersion.artwork_id == latest.c.artwork_id)
            & (ArtworkVersion.version_number == latest.c.number),
        )
        .options(
            joinedload(ArtworkVersion.artwork).joinedload(Artwork.product),
            joinedload(ArtworkVersion.uploader),
        )
        .order_by(ArtworkVersion.uploaded_at.desc())
    )
    if artwork_id:
        query = query.where(ArtworkVersion.artwork_id == artwork_id)
    return [
        Summary(
            id=row.artwork_id,
            product_code=row.artwork.product.product_code,
            product_name=row.artwork.product.product_name,
            current_version=version_info(row),
            review_state=state,
        )
        for row, state in session.execute(query)
    ]


@router.get("")
def library(user: Authenticated, session: DatabaseSession) -> list[Summary]:
    return summaries(session)


@router.get("/{artwork_id}")
def details(artwork_id: UUID, user: Authenticated, session: DatabaseSession) -> Summary:
    rows = summaries(session, artwork_id)
    if not rows:
        raise HTTPException(404, "Artwork not found")
    return rows[0]


@router.get("/{artwork_id}/versions")
def history(
    artwork_id: UUID, user: Authenticated, session: DatabaseSession
) -> list[Version]:
    query = (
        select(ArtworkVersion)
        .options(joinedload(ArtworkVersion.uploader))
        .where(ArtworkVersion.artwork_id == artwork_id)
        .order_by(ArtworkVersion.version_number.desc())
    )
    versions = [version_info(v) for v in session.scalars(query)]
    if not versions:
        raise HTTPException(404, "Artwork not found")
    return versions


def lookup(session: Session, artwork_id: UUID, version_id: UUID) -> ArtworkVersion:
    version = session.scalar(
        select(ArtworkVersion)
        .options(joinedload(ArtworkVersion.uploader))
        .where(ArtworkVersion.artwork_id == artwork_id, ArtworkVersion.id == version_id)
    )
    if not version:
        raise HTTPException(404, "Version not found")
    return version


@router.get("/{artwork_id}/versions/{version_id}")
def metadata(
    artwork_id: UUID, version_id: UUID, user: Authenticated, session: DatabaseSession
) -> Version:
    return version_info(lookup(session, artwork_id, version_id))


@router.get(
    "/{artwork_id}/versions/{version_id}/preview",
    responses={502: {"description": "Signing failed"}},
)
def preview(
    artwork_id: UUID,
    version_id: UUID,
    user: Authenticated,
    session: DatabaseSession,
    storage: PrivateStorage,
    response: Response,
) -> Preview:
    """Issue a temporary bearer link to one authorized version."""
    path = lookup(session, artwork_id, version_id).object_path
    session.close()
    response.headers["Cache-Control"] = "private, no-store"
    return Preview(url=storage.sign(path), expires_in=PREVIEW_SECONDS)
