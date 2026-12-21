import re
from collections import Counter
from difflib import SequenceMatcher

from rapidfuzz.distance import DamerauLevenshtein
from rapidfuzz.fuzz import ratio

from app.validation.matching import canonical
from app.validation.report import Checks

HEADINGS = (
    "directions",
    "directions for use",
    "how to use",
    "ingredients",
    "ingredient list",
    "caution",
    "cautions",
    "warning",
    "warnings",
    "storage",
    "customer care",
    "manufactured by",
    "marketed by",
    "net quantity",
    "batch no",
    "expiry",
    "use before",
)


def typo(a: str, b: str) -> bool:
    first, second = canonical(a), canonical(b)
    if first == second or re.findall(r"\d+", first) != re.findall(r"\d+", second):
        return False
    return len(first) >= 4 and DamerauLevenshtein.distance(first, second) <= (
        1 if len(first) < 9 else 2
    )


def identity(c: Checks):
    m = c.match
    field = "product_name"
    if c.missing("1.1", field, "Product name as listed in the master"):
        return
    if not c.master:
        c.add(
            "1.1",
            "VERIFY_PRODUCT",
            field,
            "One unambiguous product",
            "No reliable match. Master-dependent comparisons are withheld.",
            review=True,
        )
        return
    p = c.master
    if m.state == "selection_conflict":
        c.add(
            "1.1",
            "PRODUCT_SELECTION",
            field,
            m.selected_code,
            "The observed name points to a different product. Verify the link.",
            observed=f"{p.product_code} · {c.text(field)}",
            review=True,
        )
    title = m.candidates[0].observed_title
    if canonical(title) != canonical(p.product_name):
        spelling = typo(title, p.product_name)
        supported = any(
            canonical(title) == canonical(" ".join(e.text for e in r.evidence))
            and (
                r.status == "extracted"
                or (
                    r.normalized != r.raw
                    and r.status == "ambiguous"
                    and all((e.confidence or 0) >= 65 for e in r.evidence)
                )
            )
            for r in c.rows(field)
        )
        c.add(
            "2.2" if spelling else "1.1",
            "PRODUCT_SPELLING" if spelling else "PRODUCT_NAME_MISMATCH",
            field,
            p.product_name,
            "Name differs from the master (rule 1.1)."
            if spelling
            else "The closest supported product has another name.",
            observed=title,
            review=not supported,
        )


def ingredients(c: Checks):
    field = "ingredients"
    if (
        c.missing("1.11", field, "Complete ingredient list in master order")
        or not c.master
    ):
        return
    actual = c.rows(field)
    expected = [i.name for i in c.master.ingredients]
    left = [canonical(s.raw) for s in actual]
    right = list(map(canonical, expected))
    if left == right:
        if c.uncertain(field):
            c.add(
                "1.11",
                "VERIFY_INGREDIENTS",
                field,
                ", ".join(expected),
                "The transcription matches but OCR support is uncertain.",
                review=True,
            )
        return
    if Counter(left) == Counter(right):
        c.add(
            "1.11",
            "INGREDIENT_ORDER",
            field,
            ", ".join(expected),
            "The same ingredients appear in a different sequence.",
            review=c.uncertain(field),
        )
        return
    for tag, i, j, a, b in SequenceMatcher(
        None, left, right, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        rows = actual[i:j]
        observed = ", ".join(r.raw for r in rows) or "No entry"
        target = ", ".join(expected[a:b]) or "No additional entry"
        spelling = j - i == b - a == 1 and typo(left[i], right[a])
        code = {
            "insert": "MISSING_INGREDIENT",
            "delete": "EXTRA_INGREDIENT",
            "replace": "INGREDIENT_MISMATCH",
        }[tag]
        c.add(
            "2.2" if spelling else "1.11",
            "INGREDIENT_SPELLING" if spelling else code,
            field,
            target,
            f"Check master position {a + 1} against the printed list (rule 1.11).",
            observed=observed,
            review=c.uncertain(field),
            boxes=[e.box for r in rows for e in r.evidence] or c.boxes(field),
        )


def headings(c: Checks):
    for r in c.rows("headings"):
        text = canonical(r.raw)
        if text in HEADINGS:
            continue
        best = max(HEADINGS, key=lambda h: ratio(h, text))
        if typo(text, best):
            c.add(
                "2.2",
                "HEADING_SPELLING",
                "headings",
                best.title(),
                "Heading is close to a standard section label.",
                observed=r.raw,
                boxes=[e.box for e in r.evidence],
                review=r.status != "extracted"
                or not any(canonical(e.text) == text for e in r.evidence),
            )
