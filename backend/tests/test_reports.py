import csv
import io
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_artworks import create
from test_artworks import workspace as workspace
from test_extraction import CONFIG
from test_runs import ready as ready
from test_validation_api import analyze

from app.auth import verify_identity
from app.extraction import service
from app.extraction.gemini import ProviderFailure
from app.main import app
from app.models import Product, Profile
from app.reports import render, safe_cell
from app.validation import api
from app.validation.report import Finding, Report


def parsed(data):
    rows = list(csv.reader(io.StringIO(data.decode("utf8"), newline=""), strict=True))
    assert rows[0] == ["artwork", "error_type", "detail"]
    assert all(len(row) == 3 for row in rows)
    return rows[1:]


def test_csv_contract():
    label = '=1+2, "crème".jpg'
    r = Report(
        match=dict(state="matched", matched_code="P", selected_code="P", candidates=[]),
        outcome="no_findings",
        findings=[],
        measurements=[],
        uncertain_fields=[],
    )
    assert parsed(render(label, r))[0][:2] == ["'" + label, "NONE"]
    r.uncertain_fields = ["mrp", "title"]
    r.outcome = "review"
    assert [row[1] for row in parsed(render(label, r))] == ["MANUAL_REVIEW"] * 2
    f = Finding(
        rule="1.3",
        code="PRICE_MISMATCH",
        field="mrp",
        level="issue",
        observed='₹50,\r\n"tax"',
        expected="₹54",
        detail="Price differs.",
        boxes=[],
    )
    r.uncertain_fields = []
    r.outcome = "issues"
    r.findings = [f]
    [row] = parsed(render(label, r))
    assert row[1] == f.code and all(
        x in row[2] for x in (f.rule, f.observed, f.expected, f.detail)
    )
    r.uncertain_fields = ["mrp", "title"]
    r.findings.extend(
        [
            f.model_copy(update={"code": "OTHER"}),
            f.model_copy(update={"level": "review"}),
        ]
    )
    assert [row[1] for row in parsed(render(label, r))] == [
        f.code,
        "OTHER",
        "MANUAL_REVIEW",
        "MANUAL_REVIEW",
    ]
    assert render(label, r) == render(label, r)


def test_formula_prefixes():
    for prefix in (
        "=",
        "  +",
        "-",
        "@",
        "\t",
        "\r",
        "\n",
        "\ufeff",
        "\x00",
        "  ＝",
        "\u200b@",
    ):
        assert safe_cell(prefix + "1") == "'" + prefix + "1"
    assert safe_cell("ordinary-name") == "ordinary-name"


@pytest.mark.anyio
async def test_scoped_reports(ready, monkeypatch):
    client, _, db, uid, (first, second) = ready
    monkeypatch.setattr("app.reviews.config", lambda: CONFIG)
    url, body = await analyze(client, first)
    base = first.removesuffix("extraction") + "reports"
    csv_url = base + "/check.csv"
    assert (await client.get(base)).json() == []
    assert (await client.get(csv_url)).status_code == 409
    check = (await client.post(url, json=body)).json()
    old = csv_url + "?report_id=" + check["id"]
    response = await client.get(csv_url)
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["content-disposition"] == (
        f'attachment; filename="packproof-{url.split("/")[-4]}-v1-{check["id"]}.csv"'
    )
    issues = [f["code"] for f in check["report"]["findings"] if f["level"] == "issue"]
    assert [
        row[1] for row in parsed(response.content) if row[1] != "MANUAL_REVIEW"
    ] == issues
    assert (await client.get(old)).content == response.content
    assert (await client.get(base)).json()[0]["id"] == check["id"]
    for part in (check["id"], url.split("/")[-4], check["version_id"]):
        assert (await client.get(old.replace(part, str(uuid4())))).status_code == 404
    other = second.split("/")[-2]
    assert (
        await client.get(old.replace(check["version_id"], other))
    ).status_code == 404
    with Session(db) as s, s.begin():
        s.scalar(select(Product)).mrp_inr = 50
    assert (await client.get(csv_url)).status_code == 409
    new = (await client.post(url, json=body)).json()
    assert {r["id"] for r in (await client.get(base)).json()} == {
        check["id"],
        new["id"],
    }
    assert new["id"] in (await client.get(csv_url)).headers["content-disposition"]
    assert (await client.get(old)).content == response.content
    with Session(db) as s, s.begin():
        s.get(Profile, uid).active = False
    for path in (base, csv_url, old):
        assert (await client.get(path)).status_code == 403
    monkeypatch.delitem(app.dependency_overrides, verify_identity)
    for path in (base, csv_url, old):
        assert (await client.get(path)).status_code == 401


@pytest.mark.anyio
async def test_clean_snapshot_requires_complete_evidence_and_correct_parent(
    ready, monkeypatch
):
    client, _, _, _, (first, second) = ready
    monkeypatch.setattr("app.reviews.config", lambda: CONFIG)
    url, body = await analyze(client, first)
    original = api.validate

    def clean(*args):
        report = original(*args)
        report.match.matched_code = report.match.selected_code
        report.match.state = "matched"
        report.outcome = "no_findings"
        report.findings = []
        report.uncertain_fields = []
        return report

    monkeypatch.setattr(api, "validate", clean)
    check = (await client.post(url, json=body)).json()
    export = first.removesuffix("extraction") + "reports/check.csv"
    other = (await create(client)).json()
    wrong = export.replace(url.split("/")[-4], other["artwork_id"])
    assert (
        await client.get(wrong, params={"report_id": check["id"]})
    ).status_code == 404

    def unexpected(*args):
        pytest.fail("Reporting must not reprocess evidence")

    with monkeypatch.context() as scope:
        scope.setattr(api, "validate", unexpected)
        scope.setattr(service, "transcribe", unexpected)
        scope.setattr(service, "recognize", unexpected)
        [row] = parsed((await client.get(export)).content)
        assert row[1] == "NONE"
        dashboard = (await client.get("/api/v1/dashboard")).json()
    # The clean snapshot belongs to v1. Both current versions still need checks.
    assert dashboard["awaiting_checks"] == 2
    assert dashboard["printable"] == dashboard["no_confirmed"] == 0
    latest, body = await analyze(client, second)
    assert (await client.post(latest, json=body)).status_code == 200
    dashboard = (await client.get("/api/v1/dashboard")).json()
    assert dashboard["no_confirmed"] == 1
    assert dashboard["printable"] == dashboard["with_manual"] == 0


@pytest.mark.anyio
async def test_incomplete_is_never_clean(ready, monkeypatch):
    client, _, _, _, routes = ready
    monkeypatch.setattr("app.reviews.config", lambda: CONFIG)

    def fail(*args):
        raise ProviderFailure("quota")

    for route, method in zip(routes, ("transcribe", "recognize"), strict=True):
        monkeypatch.setattr(service, method, fail)
        url, body = await analyze(client, route)
        export = route.removesuffix("extraction") + "reports/check.csv"
        if method == "transcribe":
            check = (await client.post(url, json=body)).json()
            assert (
                await client.get(export, params={"report_id": check["id"]})
            ).status_code == 409
        assert (await client.get(export)).status_code == 409
