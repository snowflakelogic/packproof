from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select

from app.auth import auth_responses, current_user
from app.catalog import ProductDetail, ProductSummary, product_details
from app.database import DatabaseSession, ErrorResponse
from app.models import Product

router = APIRouter(
    prefix="/api/v1/products",
    tags=["Products"],
    responses=auth_responses,
    dependencies=[Depends(current_user)],
)


@router.get("")
def list_products(session: DatabaseSession) -> list[ProductSummary]:
    """List product master records by code. Decimal amounts are JSON strings."""
    query = select(Product).order_by(Product.product_code)
    return [ProductSummary.model_validate(item) for item in session.scalars(query)]


@router.get(
    "/{product_code}",
    responses={404: {"model": ErrorResponse, "description": "Unknown product code"}},
)
def get_product(
    product_code: Annotated[str, Path(min_length=1, max_length=64)],
    session: DatabaseSession,
) -> ProductDetail:
    """Get one product with ingredients and approved claims in source order."""
    query = product_details().where(
        Product.product_code == product_code.strip().upper()
    )
    product = session.scalar(query)
    if product is None:
        raise HTTPException(404, "Product not found")
    return ProductDetail.model_validate(product)
