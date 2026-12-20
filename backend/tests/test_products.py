from uuid import uuid4

import httpx
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import database
from app.auth import Identity, verify_identity
from app.main import app
from app.models import Profile, Role, UserRole
from app.seed import import_master


@pytest.fixture
async def client(engine, monkeypatch):
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    identity = Identity(user_id=uuid4(), email="test@example.invalid")
    with Session(engine) as session, session.begin():
        session.add(Profile(user_id=identity.user_id, display_name="Test"))
        session.flush()
        session.add(UserRole(user_id=identity.user_id, role=Role.DESIGNER))
    monkeypatch.setitem(app.dependency_overrides, verify_identity, lambda: identity)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.mark.anyio
async def test_empty_catalogue_and_unknown_product(client):
    assert (await client.get("/api/v1/products")).json() == []
    result = await client.get("/api/v1/products/UNKNOWN")
    assert result.status_code == 404
    assert result.json() == {"detail": "Product not found"}


@pytest.mark.anyio
async def test_read_catalogue(client, engine, master):
    import_master(engine, master)
    health = await client.get("/health/db")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    result = await client.get("/api/v1/products")
    assert result.status_code == 200
    items = result.json()
    assert [item["product_code"] for item in items] == ["T1", "T2"]
    assert items[0] == {
        "product_code": "T1",
        "product_name": "Day Cream",
        "variant": "Soft, light",
        "net_quantity_value": "12.500",
        "net_quantity_unit": "g",
        "mrp_inr": "45.60",
    }
    result = await client.get("/api/v1/products/t1")
    assert result.status_code == 200
    assert result.json() == {
        **items[0],
        "ingredients": [
            {"position": 1, "name": "Water"},
            {"position": 2, "name": "Oil"},
        ],
        "approved_claims": [
            {"position": 1, "claim": "Smooth, soft"},
            {"position": 2, "claim": "Fresh"},
        ],
    }
    assert (await client.post("/api/v1/products")).status_code == 405


@pytest.mark.anyio
@pytest.mark.parametrize(
    "path", ["/health/db", "/api/v1/products", "/api/v1/products/T1"]
)
async def test_database_errors_are_sanitized(path, client, monkeypatch):
    def offline():
        raise OperationalError("private query", {}, Exception("confidential"))

    monkeypatch.setattr(database, "get_engine", offline)
    result = await client.get(path)
    assert result.status_code == 503
    assert result.json() == {"detail": "Database unavailable"}
    assert (await client.get("/health")).json() == {"status": "ok"}


@pytest.mark.anyio
async def test_documented_routes(client):
    schema = (await client.get("/openapi.json")).json()
    for path in ["/health/db", "/api/v1/products", "/api/v1/products/{product_code}"]:
        responses = schema["paths"][path]["get"]["responses"]
        assert "200" in responses and "503" in responses
        if "product_code" in path:
            assert "404" in responses
