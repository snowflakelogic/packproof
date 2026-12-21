from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_artworks import ROOT, create, revise
from test_artworks import workspace as workspace
from test_extraction import CONFIG, ocr, sample

from app.auth import verify_identity
from app.extraction import api, service
from app.extraction.gemini import ProviderFailure, Transcript
from app.main import app
from app.models import ExtractionRun, Role, UserRole

CONSENT = {"confirm_fictional": True}


@pytest.fixture
async def ready(workspace, monkeypatch):
    client, bucket, db, uid = workspace
    first = (await create(client)).json()
    path = ROOT + "/" + first["artwork_id"]
    second = (await revise(client, path)).json()
    routes = [path + "/versions/" + v["id"] + "/extraction" for v in (first, second)]
    monkeypatch.setattr(api, "config", lambda: CONFIG)
    monkeypatch.setattr(bucket, "download", bucket.objects.__getitem__, raising=False)
    monkeypatch.setattr(service, "recognize", lambda *_: ocr("MRP Rs 12"))
    monkeypatch.setattr(
        service, "transcribe", lambda *_: (Transcript(**sample(mrp=["MRP Rs 12"])), 40)
    )
    return client, bucket, db, uid, routes


@pytest.mark.anyio
async def test_permissions(ready, monkeypatch):
    client, _, db, uid, (url, _) = ready
    wrong = url.replace(url.split("/")[-4], str(uuid4()))
    assert (await client.post(wrong, json=CONSENT)).status_code == 404
    assert (
        await client.post(url, json={**CONSENT, "model": "other"})
    ).status_code == 422
    assert (
        await client.post(url, json={"confirm_fictional": False})
    ).status_code == 422
    with Session(db) as session, session.begin():
        session.get(UserRole, uid).role = Role.QUALITY
    for action in ("", "/retry"):
        body = {**CONSENT, "run_id": str(uuid4())} if action else CONSENT
        assert (await client.post(url + action, json=body)).status_code == 403
    assert (await client.get(url)).json() is None
    monkeypatch.delitem(app.dependency_overrides, verify_identity)
    assert (await client.post(url, json=CONSENT)).status_code == 401
    assert (await client.get(url)).status_code == 401


@pytest.mark.anyio
async def test_two_versions_and_reuse(ready):
    client, _, db, _, (url, second) = ready
    r = await client.post(url, json=CONSENT)
    assert r.status_code == 202 and r.json()["status"] == "running"
    run = (await client.get(url)).json()
    assert run["status"] == "success"
    assert (await client.post(url, json=CONSENT)).json()["id"] == run["id"]
    assert (await client.get(second)).json() is None
    result = "/result?run_id=" + run["id"]
    assert (await client.get(second + result)).status_code == 404
    assert (await client.get(url + result)).json()["result"]["tokens"] == 40
    assert (
        await client.post(url + "/retry", json={**CONSENT, "run_id": run["id"]})
    ).status_code == 409
    await client.post(second, json=CONSENT)
    with Session(db) as session:
        assert len(set(session.scalars(select(ExtractionRun.version_id)))) == 2


@pytest.mark.anyio
async def test_ocr_partial_and_retry(ready, monkeypatch):
    client, _, _, _, (url, _) = ready

    def quota(*args):
        raise ProviderFailure("quota")

    with monkeypatch.context() as m:
        m.setattr(service, "transcribe", quota)
        await client.post(url, json=CONSENT)
    run = (await client.get(url)).json()
    assert run["status"] == "partial" and run["error"] == "quota"
    assert (await client.post(url, json=CONSENT)).status_code == 409
    retry = {**CONSENT, "run_id": run["id"]}
    assert (await client.post(url + "/retry", json=retry)).status_code == 202
    assert (await client.post(url + "/retry", json=retry)).status_code == 409
    assert (await client.get(url)).json()["status"] == "success"
    old = (await client.get(url + "/result?run_id=" + run["id"])).json()
    assert old["result"]["transcript"] is None and old["result"]["ocr"]["lines"]


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["ocr", "integrity", "storage"])
async def test_failures(ready, monkeypatch, failure):
    client, bucket, _, _, (url, _) = ready

    def offline(*args):
        raise HTTPException(502, "private")

    if failure == "integrity":
        monkeypatch.setattr(bucket, "download", lambda _: b"changed")
    elif failure == "storage":
        monkeypatch.setattr(bucket, "download", offline)
    else:
        monkeypatch.setattr(service, "recognize", offline)
    await client.post(url, json=CONSENT)
    result = await client.get(url)
    assert result.json()["error"] == failure and "private" not in result.text


@pytest.mark.anyio
async def test_duplicate_and_interruption(ready, monkeypatch):
    client, _, db, uid, (_, url) = ready
    monkeypatch.setattr("app.reviews.config", lambda: CONFIG)
    vid = UUID(url.split("/")[-2])

    def start(_):
        try:
            return service.reserve(db, vid, uid, CONFIG.gemini_model, None)[1]
        except HTTPException as e:
            assert e.status_code == 409
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(start, range(2))) == [False, True]
    with Session(db) as session, session.begin():
        session.scalar(select(ExtractionRun)).started_at = datetime.now(
            UTC
        ) - timedelta(minutes=6)
    run = (await client.get(url)).json()
    assert run["error"] == "interrupted"
    item = (await client.get("/api/v1/dashboard")).json()["items"][0]
    assert item["extraction"] == "failed" and not item["checked"]
    response = await client.post(url + "/retry", json={**CONSENT, "run_id": run["id"]})
    assert response.status_code == 202
    assert (await client.get(url)).json()["status"] == "success"


def test_lease_uses_actual_instant_across_session_offsets():
    now = datetime.now(UTC)
    for offset in (330, -300):
        stamp = now.astimezone(timezone(timedelta(minutes=offset)))
        run = service.Run(
            id=uuid4(),
            version_id=uuid4(),
            status="running",
            model="test",
            pipeline="test",
            started_at=stamp,
            finished_at=None,
            duration_ms=None,
            error=None,
        )
        assert run.started_utc == now and not run.stale
        run.started_at -= timedelta(minutes=6)
        assert run.stale


@pytest.mark.anyio
async def test_retry_persistence_without_second_model_request(ready, monkeypatch):
    client, _, _, _, (url, _) = ready
    original = service.finish
    calls = []

    def flaky(*args):
        calls.append(args[3])
        if len(calls) == 1:
            raise OperationalError("private", {}, Exception())
        original(*args)

    monkeypatch.setattr(service, "finish", flaky)
    await client.post(url, json=CONSENT)
    assert len(calls) == 2 and calls[0] is calls[1]
    assert (await client.get(url)).json()["status"] == "success"
