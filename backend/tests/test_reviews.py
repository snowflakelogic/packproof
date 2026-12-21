import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_artworks import ROOT, create, revise
from test_artworks import workspace as workspace
from test_extraction import CONFIG, ocr, sample
from test_runs import CONSENT
from test_workflow import ORDER

from app.auth import Identity, verify_identity
from app.extraction import service
from app.extraction.gemini import ProviderFailure, Transcript
from app.main import app
from app.models import Product, Profile, ReviewEvent, Role, UserRole
from app.validation import api

pytestmark = pytest.mark.anyio


@pytest.fixture
async def setup(workspace, monkeypatch):
    client, bucket, db, uid = workspace
    v = (await create(client)).json()
    path = ROOT + "/" + v["artwork_id"]
    url = path + "/versions/" + v["id"]
    ids = {Role.DESIGNER: uid}
    with Session(db) as s, s.begin():
        for stage in ORDER:
            actor = ids[stage] = uuid4()
            s.add(Profile(user_id=actor, display_name=stage))
            s.flush()
            s.add(UserRole(user_id=actor, role=Role(stage)))

    def login(stage):
        ident = Identity(user_id=ids[stage], email="local@example.invalid")
        monkeypatch.setitem(app.dependency_overrides, verify_identity, lambda: ident)

    monkeypatch.setattr("app.reviews.config", lambda: CONFIG)
    monkeypatch.setattr("app.extraction.api.config", lambda: CONFIG)
    monkeypatch.setattr(bucket, "download", bucket.objects.__getitem__, raising=False)
    monkeypatch.setattr(service, "recognize", lambda *_: ocr("MRP Rs 12"))
    monkeypatch.setattr(
        service, "transcribe", lambda *_: (Transcript(**sample(mrp=["MRP Rs 12"])), 40)
    )
    original = api.validate

    async def analyze(base, issues=False):
        login("designer")
        r = await client.post(base + "/extraction", json=CONSENT)
        assert r.status_code == 202

        def controlled(*args):
            report = original(*args)
            if not issues:
                report.findings = [f for f in report.findings if f.level == "review"]
                report.outcome = "review"
            return report

        with monkeypatch.context() as m:
            m.setattr(api, "validate", controlled)
            r = await client.post(base + "/validation", json={"run_id": r.json()["id"]})
        assert r.status_code == 200
        return r.json()["id"]

    return client, db, ids, login, path, url, analyze


def body(view):
    return dict(
        cursor=view["cursor"],
        report_id=view["report_id"],
        comment="  Checked the unclear title against the original.  ",
        acknowledged=True,
    )


@pytest.mark.parametrize("stop", range(6))
async def test_complete_or_reject_with_reset(setup, stop):
    client, _, _, login, path, url, analyze = setup
    report = await analyze(url)
    w = url + "/workflow"
    for i, role in enumerate(ORDER):
        login(role)
        view = (await client.get(w)).json()
        assert view["state"] == role and view["can_approve"] and view["can_reject"]
        assert view["elapsed_ms"] >= 0 and view["report_id"] == report
        assert not view["printable_version_id"]
        action = "/reject" if stop == i else "/approve"
        r = await client.post(w + action, json=body(view))
        assert r.status_code == 200
        after = r.json()
        last = after["events"][-1]
        assert last["actor_role"] == last["actor_name"] == role
        assert last["duration_ms"] >= 0 and last["report_id"] == report
        assert last["comment"] == body(view)["comment"].strip()
        assert (await client.post(w + action, json=body(view))).status_code == 409
        if i == stop:
            assert after["responsible"] == "designer" and after["state"] == "rejected"
            assert not after["printable_version_id"]
            break
    else:
        assert (
            after["state"] == "ready"
            and after["printable_version_id"] == view["version_id"]
        )
    assert (await client.post(w + "/approve", json=body(after))).status_code == 409
    login("designer")
    v2 = (await revise(client, path)).json()
    fresh = (await client.get(path + "/versions/" + v2["id"] + "/workflow")).json()
    assert fresh["state"] == ORDER[0] and len(fresh["events"]) == 1
    old = (await client.get(w)).json()
    assert old["events"][:-1] == after["events"]
    assert old["total_ms"] == after["total_ms"]
    assert not old["printable_version_id"] and old["state"] == "superseded"
    assert (await client.post(w + "/approve", json=body(after))).status_code == 409


async def test_security_and_missing_analysis(setup, monkeypatch):
    client, db, ids, login, _, url, _ = setup
    w = url + "/workflow"
    b = body((await client.get(w)).json())
    for role in ["designer", *ORDER[1:]]:
        login(role)
        assert (await client.post(w + "/approve", json=b)).status_code == 403
    assert (
        await client.post(w + "/approve", json=dict(b, role=ORDER[0]))
    ).status_code == 422
    assert (
        await client.get(w.replace(url.split("/")[-3], str(uuid4())))
    ).status_code == 404
    login(ORDER[0])
    assert (await client.post(w + "/approve", json=b)).status_code == 409
    for bad in ("   ", "...", "\t", "\u200b"):
        assert (
            await client.post(w + "/reject", json=dict(b, comment=bad))
        ).status_code == 422
    login("designer")
    with Session(db) as s, s.begin():
        s.get(UserRole, ids["designer"]).role = Role.DESIGN_LEAD
    assert (await client.post(w + "/approve", json=b)).status_code == 403
    with Session(db) as s, s.begin():
        s.get(Profile, ids["designer"]).active = False
    assert (await client.post(w + "/reject", json=b)).status_code == 403
    for verb in (client.patch, client.delete):
        assert (await verb(w)).status_code == 405
    monkeypatch.delitem(app.dependency_overrides, verify_identity)
    assert (await client.post(w + "/approve", json=b)).status_code == 401
    assert (await client.get(w)).status_code == 401


async def test_confirmed_and_changed_evidence(setup):
    client, db, _, login, _, url, analyze = setup
    w = url + "/workflow"
    await analyze(url, True)
    login(ORDER[0])
    b = body((await client.get(w)).json())
    assert (
        await client.post(w + "/approve", json=dict(b, acknowledged=False))
    ).status_code == 422
    assert (
        await client.post(w + "/approve", json=dict(b, report_id=None))
    ).status_code == 409
    assert (await client.post(w + "/approve", json=b)).status_code == 200
    login(ORDER[1])
    b = body((await client.get(w)).json())
    assert (await client.post(w + "/approve", json=b)).status_code == 409
    with Session(db) as s, s.begin():
        s.scalar(select(Product)).mrp_inr = 123
    stale = (await client.get(w)).json()
    assert not stale["can_approve"] and "changed" in stale["block"]
    assert (await client.post(w + "/reject", json=b)).status_code == 409
    assert (await client.post(w + "/reject", json=body(stale))).status_code == 200


@pytest.mark.parametrize("other", ["approve", "reject"])
async def test_competing_decisions(setup, other):
    client, _, _, login, _, url, analyze = setup
    await analyze(url)
    login(ORDER[0])
    w = url + "/workflow"
    b = body((await client.get(w)).json())
    pair = await asyncio.gather(
        *(client.post(w + "/" + action, json=b) for action in ["approve", other])
    )
    assert sorted(r.status_code for r in pair) == [200, 409]
    after = (await client.get(w)).json()
    assert len(after["events"]) == 2
    assert after["state"] in ("brand_manager", "rejected")


async def test_newer_history_between_read_and_write(setup, monkeypatch):
    from app import reviews

    client, _, _, login, _, url, analyze = setup
    await analyze(url)
    login(ORDER[0])
    path = url + "/workflow"
    old = (await client.get(path)).json()
    assert (await client.post(path + "/approve", json=body(old))).status_code == 200
    # Simulate the losing request having read the previous stage before commit.
    with monkeypatch.context() as m:
        m.setattr(reviews, "inspect_review", lambda *_: reviews.Workflow(**old))
        assert (await client.post(path + "/reject", json=body(old))).status_code == 409
    assert len((await client.get(path)).json()["events"]) == 2


async def test_new_catalogue_holds_print_and_retains_prior_signatures(setup):
    client, db, ids, login, _, url, analyze = setup
    report_id = await analyze(url)
    w = url + "/workflow"
    for stage in ORDER:
        login(stage)
        b = body((await client.get(w)).json())
        assert (await client.post(w + "/approve", json=b)).status_code == 200
    before = (await client.get(w)).json()
    assert before["printable_version_id"]
    with Session(db) as s, s.begin():
        s.get(Profile, ids[ORDER[0]]).display_name = "Renamed"
        s.get(UserRole, ids[ORDER[0]]).role = Role.QUALITY
        s.scalar(select(Product)).mrp_inr = 111
    after = (await client.get(w)).json()
    assert not after["printable_version_id"] and after["block"]
    assert before["events"] == after["events"]
    assert all(e["report_id"] == report_id for e in after["events"][1:])
    assert (await client.get(url + "/validation/" + report_id)).status_code == 200


async def test_atomic_rejection_failure_and_active_revision(setup):
    client, db, _, login, path, url, _ = setup
    w = url + "/workflow"
    login(ORDER[0])
    b = body((await client.get(w)).json())

    def fail(*args):
        raise OperationalError("internal", {}, Exception())

    event.listen(ReviewEvent, "before_insert", fail)
    try:
        assert (await client.post(w + "/reject", json=b)).status_code == 503
    finally:
        event.remove(ReviewEvent, "before_insert", fail)
    assert body((await client.get(w)).json()) == b
    login("designer")
    assert (await revise(client, path)).status_code == 201
    login(ORDER[0])
    assert (await client.post(w + "/reject", json=b)).status_code == 409


@pytest.mark.parametrize("failure", ["partial", "failed"])
async def test_incomplete_evidence_only_permits_rejection(setup, monkeypatch, failure):
    client, _, _, login, _, url, _ = setup

    def unavailable(*_):
        raise ProviderFailure("quota")

    monkeypatch.setattr(
        service, "transcribe" if failure == "partial" else "recognize", unavailable
    )
    assert (await client.post(url + "/extraction", json=CONSENT)).status_code == 202
    run = (await client.get(url + "/extraction")).json()
    assert run["status"] == failure
    if failure == "partial":
        assert (
            await client.post(url + "/validation", json={"run_id": run["id"]})
        ).status_code == 200
    login(ORDER[0])
    w = url + "/workflow"
    view = (await client.get(w)).json()
    assert not view["can_approve"] and view["can_reject"]
    assert (await client.post(w + "/approve", json=body(view))).status_code == 409
    assert (await client.post(w + "/reject", json=body(view))).status_code == 200
