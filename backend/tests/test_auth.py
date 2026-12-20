from time import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from app import auth, database
from app.auth import require_roles
from app.main import app
from app.models import Profile, Role, UserRole

ISSUER = "https://example.invalid/auth/v1"
ME = "/api/v1/auth/me"
PRODUCTS = "/api/v1/products"
pytestmark = pytest.mark.anyio


@pytest.fixture
def subject():
    return uuid4()


@pytest.fixture
def issue(subject, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    keys = SimpleNamespace(
        get_signing_key=lambda kid: SimpleNamespace(key=key.public_key())
    )
    monkeypatch.setattr(auth, "signing_keys", lambda: (ISSUER, keys))

    def sign(*, wrong_key=False, **changes):
        payload = {
            "iss": ISSUER,
            "aud": "authenticated",
            "iat": int(time()),
            "exp": int(time()) + 300,
            "sub": str(subject),
            "session_id": str(uuid4()),
            "role": "authenticated",
            "email": "demo@example.invalid",
            **changes,
        }
        private = ec.generate_private_key(ec.SECP256R1()) if wrong_key else key
        token = jwt.encode(payload, private, algorithm="ES256", headers={"kid": "test"})
        return {"Authorization": "Bearer " + token}

    return sign


@pytest.fixture
async def client(engine, monkeypatch):
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.mark.parametrize("path", [ME, PRODUCTS, PRODUCTS + "/EXAMPLE"])
async def test_private_routes_require_bearer(client, path):
    for headers in [
        {},
        {"Authorization": "Bearer invalid"},
        {"Authorization": "Basic invalid"},
    ]:
        response = await client.get(path, headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "changes",
    [
        {"wrong_key": True},
        {"exp": 1},
        {"aud": "other"},
        {"iss": "https://wrong.invalid"},
        {"iat": int(time()) + 3600},
        {"sub": "invalid"},
        {"is_anonymous": True},
        {"role": "service_role"},
        {"session_id": None},
    ],
)
async def test_invalid_signed_claims(client, issue, changes):
    response = await client.get(ME, headers=issue(**changes))
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required"}


def assign(engine, subject, role, active=True):
    with Session(engine) as session, session.begin():
        session.add(Profile(user_id=subject, display_name="Example", active=active))
        session.flush()
        if role:
            session.add(UserRole(user_id=subject, role=role))


@pytest.mark.parametrize("state", ["absent", "inactive", "unassigned"])
async def test_unprovisioned_identity_denied(client, engine, subject, issue, state):
    if state != "absent":
        assign(
            engine,
            subject,
            None if state == "unassigned" else Role.QUALITY,
            active=state != "inactive",
        )
    for path in [ME, PRODUCTS]:
        response = await client.get(
            path, headers=issue(user_metadata={"role": "quality"})
        )
        assert response.status_code == 403


@pytest.mark.parametrize("role", list(Role))
async def test_role_from_database_only(client, engine, subject, issue, role):
    assign(engine, subject, role)
    headers = {
        **issue(user_metadata={"role": "quality"}, app_metadata={"role": "quality"}),
        "X-Role": "quality",
    }
    response = await client.get(ME + "?role=quality", headers=headers)
    assert response.status_code == 200 and response.json() == {
        "user_id": str(subject),
        "email": "demo@example.invalid",
        "display_name": "Example",
        "role": role.value,
    }
    assert (await client.get(PRODUCTS, headers=headers)).status_code == 200
    assert (
        await client.post(ME, headers=headers, json={"role": "quality"})
    ).status_code == 405
    assert (
        await client.post("/api/v1/auth/register", json={"role": "quality"})
    ).status_code == 404
    assert (await client.get(ME, headers=headers)).json()["role"] == role.value


async def test_role_gate_uses_current_mapping(engine, subject, issue, monkeypatch):
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    isolated = FastAPI()

    @isolated.get("/restricted", dependencies=[Depends(require_roles(Role.QUALITY))])
    def restricted():
        return {"ok": True}

    assign(engine, subject, Role.DESIGNER)
    headers = issue(user_metadata={"role": "quality"})
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=isolated), base_url="http://test"
    ) as client:
        assert (await client.get("/restricted", headers=headers)).status_code == 403
        with Session(engine) as session, session.begin():
            session.get(UserRole, subject).role = Role.QUALITY
        assert (await client.get("/restricted", headers=headers)).status_code == 200


async def test_clock_skew_does_not_extend_expiration(client, engine, subject, issue):
    assign(engine, subject, Role.QUALITY)
    now = int(time())
    assert (await client.get(ME, headers=issue(iat=now + 1))).status_code == 200
    assert (await client.get(ME, headers=issue(exp=now))).status_code == 401


async def test_jwks_outage_is_sanitized(client, issue, monkeypatch):
    def offline():
        raise jwt.exceptions.PyJWKClientConnectionError("sensitive")

    monkeypatch.setattr(auth, "signing_keys", offline)
    response = await client.get(ME, headers=issue())
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication unavailable"}
