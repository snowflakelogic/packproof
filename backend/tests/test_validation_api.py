import asyncio
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_artworks import workspace as workspace
from test_runs import CONSENT
from test_runs import ready as ready

from app.auth import verify_identity
from app.extraction import service
from app.extraction.gemini import ProviderFailure
from app.main import app
from app.models import Product, Profile, ValidationRecord
from app.validation import api

pytestmark = pytest.mark.anyio


async def analyze(client, route):
    started = await client.post(route, json=CONSENT)
    assert started.status_code == 202
    return route.removesuffix("extraction") + "validation", {
        "run_id": started.json()["id"]
    }


async def test_access_and_scope(ready, monkeypatch):
    client, _, db, uid, (first, second) = ready
    url, body = await analyze(client, first)
    other, _ = await analyze(client, second)
    wrong = url.replace(url.split("/")[-4], str(uuid4()))
    assert (await client.post(other, json=body)).status_code == 404
    assert (await client.get(other, params=body)).status_code == 404
    assert (await client.post(wrong, json=body)).status_code == 404
    assert (await client.post(url, json={**body, "report": {}})).status_code == 422
    with Session(db) as session, session.begin():
        session.get(Profile, uid).active = False
    assert (await client.post(url, json=body)).status_code == 403
    monkeypatch.delitem(app.dependency_overrides, verify_identity)
    assert (await client.post(url, json=body)).status_code == 401
    assert (await client.get(url, params=body)).status_code == 401
    assert (await client.get(url + "/" + str(uuid4()))).status_code == 401


async def test_snapshot_reuse_and_history(ready, monkeypatch):
    client, _, db, uid, (first, second) = ready
    url, body = await analyze(client, first)
    other, _ = await analyze(client, second)
    assert (await client.get(url, params=body)).json() is None
    barrier = Barrier(2)

    def concurrent(*args):
        barrier.wait(timeout=8)
        return original(*args)

    original = api.validate
    with monkeypatch.context() as m:
        m.setattr(api, "validate", concurrent)
        r1, r2 = await asyncio.gather(*(client.post(url, json=body) for _ in range(2)))
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    result = r1.json()
    assert result["version_id"] == url.split("/")[-2]
    assert result["run_id"] == body["run_id"]
    assert result["report"]["outcome"] != "no_findings"
    response = await client.get(url, params=body)
    assert response.json() == result and "no-store" in response.headers["Cache-Control"]
    assert (await client.post(url, json=body)).json() == result
    with Session(db) as session, session.begin():
        entry = session.scalars(select(ValidationRecord)).one()
        assert entry.id == UUID(result["id"]) and entry.checked_by == uid
        session.scalar(select(Product)).mrp_inr = 50
    assert (await client.get(url, params=body)).json() is None
    assert (await client.post(url, json=body)).json()["id"] != result["id"]
    assert (await client.get(url + "/" + result["id"])).json() == result
    assert (await client.get(other + "/" + result["id"])).status_code == 404


async def test_unavailable_and_partial(ready, monkeypatch):
    client, _, _, _, (first, second) = ready

    def fail(*args):
        raise ProviderFailure("quota")

    monkeypatch.setattr(service, "transcribe", fail)
    url, body = await analyze(client, first)
    report = (await client.post(url, json=body)).json()["report"]
    assert report["outcome"] == "review"
    assert all(f["level"] == "review" for f in report["findings"])
    monkeypatch.setattr(service, "recognize", fail)
    url, body = await analyze(client, second)
    assert (await client.post(url, json=body)).status_code == 409
