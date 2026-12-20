from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models import Product


class CatalogModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)


class ProductSummary(CatalogModel):
    product_code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,63}$")
    product_name: str = Field(min_length=1)
    variant: str = Field(min_length=1)
    net_quantity_value: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    net_quantity_unit: Literal["ml", "l", "g", "kg"]
    mrp_inr: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class Ingredient(CatalogModel):
    position: int = Field(gt=0)
    name: str = Field(min_length=1)


class Claim(CatalogModel):
    position: int = Field(gt=0)
    claim: str = Field(min_length=1)


class ProductDetail(ProductSummary):
    ingredients: list[Ingredient] = Field(min_length=1)
    approved_claims: list[Claim] = Field(min_length=1)


def product_details():
    return select(Product).options(
        selectinload(Product.ingredients), selectinload(Product.approved_claims)
    )
