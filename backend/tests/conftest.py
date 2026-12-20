import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

from app.models import Base


@pytest.fixture
def engine():
    # Only use an ephemeral database for tests that write or simulate failures.
    db = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
        execution_options={"schema_translate_map": {"packproof": None}},
    )

    @event.listens_for(db, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(db)
    try:
        yield db
    finally:
        db.dispose()


@pytest.fixture
def master(tmp_path):
    path = tmp_path / "synthetic.csv"
    path.write_text(
        "product_code,product_name,variant,net_quantity,mrp_inr,"
        "ingredients_in_order,approved_claims\n"
        ' t1 , Day Cream ,"Soft, light", 12.5 G ,45.60,Water; Oil,'
        '"Smooth, soft; Fresh"\n'
        "T2,Oil,Unscented,20ml,42,Oil; Water,Lightweight\n",
        encoding="utf-8-sig",
    )
    return path
