from typing import Literal

from pydantic import BaseModel

from app.catalog import ProductDetail
from app.extraction.evidence import Reading
from app.extraction.ocr import Box
from app.extraction.service import Result
from app.validation.matching import Match, match

# Bump whenever the interpretation of stored evidence changes.
ENGINE = "rules-2"
RULES = tuple(f"1.{i}" for i in range(1, 13)) + ("2.1", "2.2", "3.1", "3.2", "3.3")


class Finding(BaseModel):
    rule: str
    code: str
    field: str
    level: Literal["issue", "review"]
    observed: str
    expected: str
    detail: str
    boxes: list[Box]


class Measurement(BaseModel):
    field: str
    box: Box
    glyph_px: float
    ingredient_px: float


class Report(BaseModel):
    engine: str = ENGINE
    match: Match
    outcome: Literal["issues", "review", "no_findings"]
    rules: tuple[str, ...] = RULES
    findings: list[Finding]
    measurements: list[Measurement]
    uncertain_fields: list[str]


class Checks:
    def __init__(self, result: Result, products: list[ProductDetail], selected: str):
        self.result = result
        self.fields: dict[str, list[Reading]] = {}
        for row in result.fields:
            self.fields.setdefault(row.field, []).append(row)
        self.match = match(self.fields, products, selected)
        self.master = next(
            (p for p in products if p.product_code == self.match.matched_code), None
        )
        self.findings: list[Finding] = []
        self.measurements: list[Measurement] = []
        self.partial = result.transcript is None or not result.ocr.lines

    def rows(self, key: str) -> list[Reading]:
        return [r for r in self.fields.get(key, []) if r.raw]

    def text(self, key: str) -> str:
        return " | ".join(r.raw for r in self.rows(key))

    def uncertain(self, key: str) -> bool:
        return any(
            r.status in {"ambiguous", "unreadable", "conflicting"}
            for r in self.fields.get(key, [])
        )

    def boxes(self, key: str) -> list[Box]:
        return [e.box for r in self.rows(key) for e in r.evidence]

    def add(
        self,
        rule: str,
        code: str,
        field: str,
        expected: str,
        detail: str,
        *,
        observed: str | None = None,
        review: bool = False,
        boxes: list[Box] | None = None,
    ):
        self.findings.append(
            Finding(
                rule=rule,
                code=code,
                field=field,
                observed=(self.text(field) or "No readable declaration")
                if observed is None
                else observed,
                level="review" if review or self.partial else "issue",
                expected=expected,
                detail=detail,
                boxes=self.boxes(field) if boxes is None else boxes,
            )
        )

    def missing(self, rule: str, key: str, expected: str, *, hint: str = "") -> bool:
        if self.rows(key):
            return False
        unreliable = (
            bool(hint)
            or not self.fields.get(key)
            or self.uncertain(key)
            or self.partial
        )
        self.add(
            rule,
            ("VERIFY_" if unreliable else "MISSING_") + key.upper(),
            key,
            expected,
            "Could not establish the value. Inspect the image."
            if unreliable
            else "No declaration found across the extracted panels.",
            observed=hint or None,
            review=unreliable,
        )
        return True

    def report(self) -> Report:
        uncertain = sorted(k for k in self.fields if self.uncertain(k))
        if self.partial:
            self.add(
                "1.1",
                "INCOMPLETE_EXTRACTION",
                "product_name",
                "Both extraction sources",
                "Partial evidence cannot establish a clean result.",
                review=True,
            )
        outcome = (
            "issues"
            if any(f.level == "issue" for f in self.findings)
            else ("review" if self.findings or uncertain else "no_findings")
        )
        return Report(
            match=self.match,
            outcome=outcome,
            findings=sorted(self.findings, key=lambda f: RULES.index(f.rule)),
            measurements=self.measurements,
            uncertain_fields=uncertain,
        )
