"""Rank products by observed text. Never select the uploader's choice by default."""

import re
import unicodedata
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from rapidfuzz.fuzz import ratio

from app.catalog import ProductDetail
from app.extraction.evidence import Reading


def canonical(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"\w+|[%+&]", value))


def names(rows: list[Reading]) -> list[str]:
    return [r.normalized or r.raw for r in rows if r.raw]


class Candidate(BaseModel):
    code: str
    name: str
    title_similarity: float
    observed_title: str
    ingredients_similarity: float | None
    supports: list[str]
    score: float


class Match(BaseModel):
    selected_code: str
    matched_code: str | None
    state: Literal["matched", "selection_conflict", "ambiguous", "unresolved"]
    candidates: list[Candidate]


def rank(product: ProductDetail, fields: dict[str, list[Reading]]) -> Candidate:
    titles = names(fields.get("product_name", []))
    variants = names(fields.get("variant", []))
    target = canonical(product.product_name)
    # A subtitle can be part of a wrapped title. Only join on an exact full match.
    combined = [
        f"{t} {v}" for t in titles for v in variants if canonical(f"{t} {v}") == target
    ]
    observed = max(
        titles + combined, key=lambda t: ratio(canonical(t), target), default=""
    )
    similarity = ratio(canonical(observed), target)
    ingredients = names(fields.get("ingredients", []))
    expected = [i.name for i in product.ingredients]
    ingredient_score = (
        ratio(list(map(canonical, ingredients)), list(map(canonical, expected)))
        if ingredients
        else None
    )
    supports = []
    if (
        ingredient_score is not None
        and len(ingredients) >= 2
        and ingredient_score >= 75
    ):
        supports.append("ingredients")
    if canonical(product.variant) in map(canonical, variants):
        supports.append("variant")
    for key, amount, unit in (
        ("mrp", product.mrp_inr, "INR"),
        ("net_quantity", product.net_quantity_value, product.net_quantity_unit),
    ):
        if any(
            r.amount
            and Decimal(r.amount) == amount
            and r.unit == unit
            and r.status == "extracted"
            for r in fields.get(key, [])
        ):
            supports.append(key)
    score = (
        similarity * 0.8
        + (10 if "ingredients" in supports else 0)
        + (6 if "variant" in supports else 0)
        + 2 * sum(k in supports for k in ("mrp", "net_quantity"))
    )
    return Candidate(
        code=product.product_code,
        name=product.product_name,
        title_similarity=round(similarity, 2),
        observed_title=observed,
        ingredients_similarity=round(ingredient_score, 2)
        if ingredient_score is not None
        else None,
        supports=supports,
        score=round(score, 2),
    )


def match(
    fields: dict[str, list[Reading]], products: list[ProductDetail], selected: str
) -> Match:
    ranked = sorted(
        (rank(p, fields) for p in products), key=lambda c: (-c.score, c.code)
    )
    result = Match(
        selected_code=selected,
        matched_code=None,
        state="unresolved",
        candidates=ranked[:3],
    )
    if not ranked:
        return result
    if not any(
        r.raw
        and (r.status == "extracted" or r.evidence)
        and r.status not in ("unreadable", "conflicting")
        for r in fields.get("product_name", [])
    ):
        return result
    top = ranked[0]
    exact = [c for c in ranked if c.title_similarity == 100]
    if len(exact) == 1:
        if exact[0] != top:
            result.state = "ambiguous"
            return result
    elif top.title_similarity < 85 or not {"ingredients", "variant"}.intersection(
        top.supports
    ):
        if top.title_similarity >= 85:
            result.state = "ambiguous"
        return result
    elif len(ranked) > 1 and top.score - ranked[1].score < 6:
        result.state = "ambiguous"
        return result
    if len(set(map(canonical, names(fields.get("product_name", []))))) > 1:
        result.state = "ambiguous"
        return result
    result.matched_code = top.code
    result.state = "matched" if selected == top.code else "selection_conflict"
    return result
