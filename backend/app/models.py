from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(schema="packproof")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("length(trim(product_code)) > 0", name="code_required"),
        CheckConstraint("length(trim(product_name)) > 0", name="name_required"),
        CheckConstraint("length(trim(variant)) > 0", name="variant_required"),
        CheckConstraint("net_quantity_value > 0", name="positive_quantity"),
        CheckConstraint("net_quantity_unit IN ('ml','l','g','kg')", name="valid_unit"),
        CheckConstraint("mrp_inr > 0", name="positive_mrp"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_code: Mapped[str] = mapped_column(String(64), unique=True)
    product_name: Mapped[str]
    variant: Mapped[str]
    net_quantity_value: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    net_quantity_unit: Mapped[str] = mapped_column(String(2))
    mrp_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    ingredients: Mapped[list[ProductIngredient]] = relationship(
        order_by="ProductIngredient.position", lazy="raise"
    )
    approved_claims: Mapped[list[ApprovedClaim]] = relationship(
        order_by="ApprovedClaim.position", lazy="raise"
    )


class ProductIngredient(Base):
    __tablename__ = "product_ingredients"
    __table_args__ = (
        CheckConstraint("position > 0", name="positive_ingredient_position"),
        CheckConstraint("length(trim(name)) > 0", name="ingredient_required"),
    )

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]


class ApprovedClaim(Base):
    __tablename__ = "approved_claims"
    __table_args__ = (
        CheckConstraint("position > 0", name="positive_claim_position"),
        CheckConstraint("length(trim(claim)) > 0", name="claim_required"),
        UniqueConstraint("product_id", "claim"),
    )

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    claim: Mapped[str]


class Role(StrEnum):
    DESIGNER = "designer"
    DESIGN_LEAD = "design_lead"
    BRAND_MANAGER = "brand_manager"
    REGULATORY = "regulatory"
    QUALITY = "quality"
    PRINT_VENDOR = "print_vendor"


class Profile(Base):
    __tablename__ = "profiles"

    # Immutable Supabase Auth subject. No application writes to auth.users.
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("profiles.user_id"), primary_key=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            values_callable=lambda roles: [r.value for r in roles],
            name="valid_role",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
        )
    )


class Artwork(Base):
    __tablename__ = "artworks"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    product: Mapped[Product] = relationship(lazy="raise")


class ArtworkVersion(Base):
    __tablename__ = "artwork_versions"
    __table_args__ = (
        UniqueConstraint("artwork_id", "version_number", name="uq_artwork_version"),
        CheckConstraint("version_number > 0", name="positive_version"),
        CheckConstraint("size_bytes BETWEEN 1 AND 10485760", name="file_size"),
        CheckConstraint(
            "width BETWEEN 1 AND 10000 AND height BETWEEN 1 AND 10000 "
            "AND width * height <= 25000000",
            name="image_dimensions",
        ),
        CheckConstraint("mime_type IN ('image/png','image/jpeg')", name="image_type"),
        CheckConstraint("length(sha256) = 64", name="hash_length"),
        CheckConstraint("status = 'uploaded'", name="version_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    artwork_id: Mapped[UUID] = mapped_column(ForeignKey("artworks.id"))
    version_number: Mapped[int]
    original_filename: Mapped[str] = mapped_column(String(255))
    object_path: Mapped[str] = mapped_column(String(128), unique=True)
    mime_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    uploader_id: Mapped[UUID] = mapped_column(
        ForeignKey("profiles.user_id"), index=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    status: Mapped[str] = mapped_column(String(32), server_default="uploaded")
    artwork: Mapped[Artwork] = relationship(lazy="raise")
    uploader: Mapped[Profile] = relationship(lazy="raise")
