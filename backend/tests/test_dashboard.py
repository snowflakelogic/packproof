from collections import Counter

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from test_artworks import create, revise
from test_artworks import workspace as workspace
from test_reviews import ORDER, body
from test_reviews import setup as setup
from test_runs import CONSENT

from app.auth import verify_identity
from app.extraction import service
from app.extraction.gemini import ProviderFailure
from app.main import app
from app.models import Product, Profile

pytestmark = pytest.mark.anyio
URL = "/api/v1/dashboard"


async def read(client):
    r = await client.get(URL)
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return r.json()


async def test_empty_and_inactive(workspace, monkeypatch):
    client, _, db, uid = workspace
    data = await read(client)
    assert data["items"] == [] and data["artworks"] == data["versions"] == 0
    assert len(data["stages"]) == 5 and all(
        s["average_ms"] is None and s["longest_pending_ms"] is None
        for s in data["stages"]
    )
    with Session(db) as s, s.begin():
        s.get(Profile, uid).active = False
    assert (await client.get(URL)).status_code == 403
    monkeypatch.delitem(app.dependency_overrides, verify_identity)
    assert (await client.get(URL)).status_code == 401


async def test_decisions_and_revisions(setup):
    client, db, _, login, path, url, analyze = setup
    data = await read(client)
    assert data["pending"] == data["awaiting_checks"] == 1
    assert data["items"][0]["confirmed"] is None and not data["items"][0]["mine"]
    await analyze(url)
    data = await read(client)
    assert data["no_confirmed"] == data["with_manual"] == 1 and data["printable"] == 0
    workflow = url + "/workflow"
    for index, role in enumerate(ORDER):
        login(role)
        data = await read(client)
        item = data["items"][0]
        assert item["mine"] and item["responsible"] == role and item["pending_ms"] >= 0
        assert data["stages"][index]["longest_pending_ms"] == item["pending_ms"]
        view = (await client.get(workflow)).json()
        after = (await client.post(workflow + "/approve", json=body(view))).json()
    data = await read(client)
    assert data["printable"] == 1 and data["pending"] == 0
    assert data["items"][0]["printable_version_id"] == after["version_id"]
    assert data["items"][0]["total_ms"] == after["total_ms"]
    for stage, decision in zip(data["stages"], after["events"][1:], strict=True):
        assert stage["completed"] == 1 and stage["rejected"] == 0
        assert (
            stage["average_ms"]
            == decision["duration_ms"]
            == stage["longest_completed_ms"]
        )
    with Session(db) as s, s.begin():
        s.scalar(select(Product)).mrp_inr = 70
    held = await read(client)
    assert held["printable"] == 0 and held["items"][0]["state"] == "ready"
    assert held["awaiting_checks"] == 1 and held["no_confirmed"] == 0
    login("designer")
    v2 = (await revise(client, path)).json()
    data = await read(client)
    assert data["artworks"] == 1 and data["versions"] == 2
    assert data["items"][0]["version_id"] == v2["id"]
    assert data["with_manual"] == data["printable"] == 0
    login(ORDER[0])
    workflow = path + "/versions/" + v2["id"] + "/workflow"
    view = (await client.get(workflow)).json()
    result = (await client.post(workflow + "/reject", json=body(view))).json()
    data = await read(client)
    assert data["returned"] == 1 and data["pending"] == 0
    assert data["items"][0]["responsible"] == "designer"
    first = data["stages"][0]
    assert first["completed"] == 2 and first["rejected"] == 1
    assert first["average_ms"] == round(
        (after["events"][1]["duration_ms"] + result["events"][1]["duration_ms"]) / 2
    )


async def test_current_check_only_and_bounded_reads(setup):
    client, db, _, login, path, url, analyze = setup
    await analyze(url, issues=True)
    with Session(db) as s, s.begin():
        s.scalar(select(Product)).mrp_inr = 50
    run = (await client.get(url + "/extraction")).json()
    check = (await client.post(url + "/validation", json={"run_id": run["id"]})).json()[
        "report"
    ]
    issues = [f for f in check["findings"] if f["level"] == "issue"]
    assert issues
    queries = []

    def count(*args):
        queries.append(1)

    event.listen(db, "before_cursor_execute", count)
    try:
        data = await read(client)
        initial = len(queries)
        assert data["with_issues"] == 1
        assert data["by_type"] == Counter(f["code"] for f in issues)
        assert data["by_category"] == Counter(f["rule"].split(".")[0] for f in issues)
        for _ in range(6):
            assert (await create(client)).status_code == 201
        queries.clear()
        more = await read(client)
        assert len(queries) == initial and initial <= 10
        assert more["artworks"] == 7 and more["awaiting_checks"] == 6
        assert more["by_type"] == data["by_type"]
        assert (await revise(client, path)).status_code == 201
        assert (await read(client))["by_type"] == {}
    finally:
        event.remove(db, "before_cursor_execute", count)


async def test_partial_and_failed_not_completed(setup, monkeypatch):
    client, _, _, _, path, url, analyze = setup

    def fail(*args):
        raise ProviderFailure("quota")

    monkeypatch.setattr(service, "transcribe", fail)
    await analyze(url)
    data = await read(client)
    assert data["awaiting_checks"] == 1 and data["items"][0]["extraction"] == "partial"
    assert data["no_confirmed"] == 0 and data["items"][0]["manual"] is None
    monkeypatch.setattr(service, "recognize", fail)
    v2 = (await revise(client, path)).json()
    await client.post(path + "/versions/" + v2["id"] + "/extraction", json=CONSENT)
    data = await read(client)
    assert data["awaiting_checks"] == 1 and data["items"][0]["extraction"] == "failed"
    assert data["no_confirmed"] == data["with_issues"] == 0
