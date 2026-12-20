"""Import a privately supplied product master without changing existing records."""

import argparse
import csv
import re
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.catalog import ProductDetail, product_details
from app.database import DatabaseUnavailable, get_engine
from app.models import ApprovedClaim, Product, ProductIngredient

COLUMNS = (
    "product_code",
    "product_name",
    "variant",
    "net_quantity",
    "mrp_inr",
    "ingredients_in_order",
    "approved_claims",
)


class InvalidMaster(ValueError):
    """Safe to show to an operator. Never include the original row."""


def parse_record(row: dict[str, str]) -> ProductDetail:
    quantity = re.fullmatch(
        r"([0-9]+(?:\.[0-9]{1,3})?)\s*(ml|l|kg|g)", row["net_quantity"].lower()
    )
    if not quantity or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", row["mrp_inr"]):
        raise InvalidMaster("Invalid quantity, unit or price.")
    claims = [item.strip() for item in row["approved_claims"].split(";")]
    if len(set(claims)) != len(claims):
        raise InvalidMaster("Duplicate approved claim.")
    ingredients = row["ingredients_in_order"].split(";")
    return ProductDetail.model_validate(
        {
            "product_code": row["product_code"].upper(),
            "product_name": row["product_name"],
            "variant": row["variant"],
            "net_quantity_value": quantity[1],
            "net_quantity_unit": quantity[2],
            "mrp_inr": row["mrp_inr"],
            "ingredients": [
                {"position": i, "name": name} for i, name in enumerate(ingredients, 1)
            ],
            "approved_claims": [
                {"position": i, "claim": claim} for i, claim in enumerate(claims, 1)
            ],
        }
    )


def read_master(path: Path) -> list[ProductDetail]:
    records = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True, skipinitialspace=True)
        header = [field.strip() for field in next(reader, [])]
        if sorted(header) != sorted(COLUMNS):
            raise InvalidMaster("Expected the seven product master columns.")
        for fields in reader:
            if not fields or (len(fields) == 1 and not fields[0].strip()):
                continue
            if len(fields) != len(header) or any("\x00" in field for field in fields):
                raise InvalidMaster(f"Malformed row at line {reader.line_num}.")
            row = dict(zip(header, (f.strip() for f in fields), strict=True))
            try:
                record = parse_record(row)
            except ValidationError, InvalidMaster:
                raise InvalidMaster(
                    f"Invalid product data at line {reader.line_num}."
                ) from None
            if record.product_code in records:
                raise InvalidMaster(
                    f"Duplicate product code at line {reader.line_num}."
                )
            records[record.product_code] = record
    if not records:
        raise InvalidMaster("No product records.")
    return list(records.values())


def make_product(record: ProductDetail) -> Product:
    return Product(
        **record.model_dump(exclude={"ingredients", "approved_claims"}),
        ingredients=[
            ProductIngredient(**item.model_dump()) for item in record.ingredients
        ],
        approved_claims=[
            ApprovedClaim(**item.model_dump()) for item in record.approved_claims
        ],
    )


def import_master(engine: Engine, path: Path) -> dict[str, int]:
    records = read_master(path)
    codes = [item.product_code for item in records]
    with Session(engine) as session, session.begin():
        query = product_details().where(Product.product_code.in_(codes))
        existing = {item.product_code: item for item in session.scalars(query)}
        for record in records:
            stored = existing.get(record.product_code)
            if stored is None:
                session.add(make_product(record))
            elif ProductDetail.model_validate(stored) != record:
                raise InvalidMaster(
                    "Existing product differs. Review before changing it."
                )
    return {"inserted": len(records) - len(existing), "unchanged": len(existing)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    try:
        summary = import_master(get_engine(), args.csv_path)
    except InvalidMaster as exc:
        print(f"Import stopped. {exc}")
        return 1
    except OSError, UnicodeError, csv.Error:
        print("Import stopped. Check the input file and UTF-8 CSV formatting.")
        return 1
    except DatabaseUnavailable, SQLAlchemyError, ValidationError:
        print("Import stopped. Check the database connection and catalogue schema.")
        return 1
    print(f"Inserted {summary['inserted']}, unchanged {summary['unchanged']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
