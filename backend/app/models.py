from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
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
