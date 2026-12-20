from decimal import Decimal

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog import ProductDetail, product_details
from app.models import ApprovedClaim, Product, ProductIngredient
from app.seed import InvalidMaster, import_master


def counts(engine):
    with Session(engine) as session:
        return [
            session.scalar(select(func.count()).select_from(table))
            for table in (Product, ProductIngredient, ApprovedClaim)
        ]


def test_repeat_import_and_whitespace(engine, master):
    assert import_master(engine, master) == {"inserted": 2, "unchanged": 0}
    assert import_master(engine, master) == {"inserted": 0, "unchanged": 2}
    assert counts(engine) == [2, 4, 3]
    with Session(engine) as session:
        query = product_details().where(Product.product_code == "T1")
        item = ProductDetail.model_validate(session.scalar(query))
    assert item.product_name == "Day Cream"
    assert item.variant == "Soft, light"
    assert item.net_quantity_value == Decimal("12.5")
    assert item.net_quantity_unit == "g"
    assert item.mrp_inr == Decimal("45.60")
    assert [(i.position, i.name) for i in item.ingredients] == [
        (1, "Water"),
        (2, "Oil"),
    ]
    assert [c.claim for c in item.approved_claims] == ["Smooth, soft", "Fresh"]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("T2", "T1"),
        ("T2", " "),
        ("Unscented", ""),
        ("20ml", "0 g"),
        ("20ml", "2oz"),
        ("20ml", "1.0001 l"),
        ("20ml", "-1 kg"),
        (",42,", ",0,"),
        (",42,", ",NaN,"),
        (",42,", ",1.001,"),
        (",42,", ",-3,"),
        ("Oil; Water", "Oil;;Water"),
        ("Lightweight", ""),
        ("Lightweight", "One; One"),
        ("Lightweight", "Extra,field"),
        ("product_name", "unknown"),
    ],
)
def test_invalid_file_never_commits(engine, master, before, after):
    master.write_text(
        master.read_text(encoding="utf-8").replace(before, after), encoding="utf-8"
    )
    with pytest.raises(InvalidMaster):
        import_master(engine, master)
    assert counts(engine) == [0, 0, 0]


def test_conflicting_seed_leaves_existing_rows_untouched(engine, master):
    import_master(engine, master)
    master.write_text(
        master.read_text(encoding="utf-8")
        .replace(" t1 ", " t3 ")
        .replace(",42,", ",40,"),
        encoding="utf-8",
    )
    with pytest.raises(InvalidMaster, match="differs"):
        import_master(engine, master)
    assert counts(engine) == [2, 4, 3]
    with Session(engine) as session:
        assert (
            session.scalar(select(Product.mrp_inr).where(Product.product_code == "T2"))
            == 42
        )


def test_database_failure_after_parent_insert_rolls_back(engine, master):
    @event.listens_for(engine, "before_cursor_execute")
    def fail_child_insert(conn, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT") and "product_ingredients" in statement:
            assert conn.scalar(select(func.count()).select_from(Product)) == 2
            raise IntegrityError("simulated", {}, Exception())

    with pytest.raises(IntegrityError):
        import_master(engine, master)
    assert counts(engine) == [0, 0, 0]
