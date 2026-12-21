import re

from rapidfuzz.fuzz import ratio

from app.validation.matching import canonical
from app.validation.report import Checks

MEDICAL = re.compile(
    r"\b(?:cures?|treat|treatment|heal|prevent|disease|medicine)\b", re.I
)
CLINICAL = re.compile(r"\bclinically[\s-]+proven\b", re.I)
ABSOLUTE = re.compile(
    r"(?<![\d.])100\s*%|\b(?:guaranteed|permanent|instant[\s-]+results|miracle)\b", re.I
)

# Narrow phrase-level equivalents only. Never strip numbers or negations.
PHRASES = (
    (
        r"\b(?:free (?:from|of) fragrance|no fragrance)\b",
        "fragrance free",
    ),
    (r"\b(?:free (?:from|of) soap|no soap)\b", "soap free"),
    (r"\b(?:suitable for|for) all skin types\b", "for all skin types"),
    (
        r"\bhelps? (?:to )?reduce the (?:appearance|look) of\b",
        "helps reduce the look of",
    ),
    (r"\b(?:non greasy formula|non greasy formulation)\b", "non greasy formula"),
    (r"\blight weight\b", "lightweight"),
    (r"\bdermatologist tested\b", "dermatologically tested"),
    (r"\bnourishes the scalp\b", "nourishes scalp"),
    (r"\b(?:for daily use|for everyday use)\b", "for daily use"),
)


def equivalent(text: str) -> str:
    result = canonical(text)
    for pattern, replacement in PHRASES:
        result = re.sub(pattern, replacement, result)
    return result


def claims(c: Checks):
    approved = [r.claim for r in c.master.approved_claims] if c.master else []
    allowed = {equivalent(s) for s in approved}
    variant = canonical(c.master.variant) if c.master else ""
    seen = set()
    for row in c.rows("claims") + c.rows("variant"):
        text = row.raw
        norm = canonical(text)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        exact = equivalent(text) in allowed
        medical = MEDICAL.findall(text)
        if not exact:
            medical += CLINICAL.findall(text)
        absolute = ABSOLUTE.findall(text)
        terms = medical + absolute
        # A variant may be split into pieces by the transcriber.
        variant_parts = (
            [canonical(part) for part in c.master.variant.split(",")]
            if c.master
            else []
        )
        descriptor = (
            norm == variant
            or norm in variant_parts
            or (
                row.field == "variant"
                and c.master
                and canonical(c.master.product_name).endswith(" " + norm)
            )
        )
        boxes = [e.box for e in row.evidence]
        uncertain = row.status != "extracted" or not boxes
        if terms:
            for rule, code, words in (
                ("3.2", "MEDICAL_CLAIM", medical),
                ("3.3", "ABSOLUTE_CLAIM", absolute),
            ):
                if words:
                    c.add(
                        rule,
                        code,
                        row.field,
                        "Remove prohibited wording",
                        "Prohibited wording: "
                        + ", ".join(dict.fromkeys(words))
                        + (
                            ". Also outside the approved list (3.1)."
                            if approved and not exact
                            else "."
                        ),
                        observed=text,
                        boxes=boxes,
                        review=uncertain,
                    )
        elif not descriptor and not exact and c.master:
            similarity = max((ratio(norm, canonical(a)) for a in approved), default=0)
            qualifiers = re.findall(r"\d+|%|\b(?:no|not|without|never|free)\b", norm)
            changed = any(
                re.findall(r"\d+|%|\b(?:no|not|without|never|free)\b", canonical(a))
                != qualifiers
                and ratio(norm, canonical(a)) >= 80
                for a in approved
            )
            review = uncertain or (
                not changed
                and (
                    similarity >= 52
                    or row.field == "variant"
                    or norm in ("unscented", "no added fragrance")
                )
            )
            c.add(
                "3.1",
                "VERIFY_CLAIM" if review else "UNAPPROVED_CLAIM",
                row.field,
                " | ".join(approved) or "No approved claims",
                "No recognized equivalent. Compare meaning with approved wording.",
                observed=text,
                review=review,
                boxes=boxes,
            )
    if c.uncertain("claims") and not c.rows("claims"):
        c.add(
            "3.1",
            "VERIFY_CLAIMS",
            "claims",
            "Readable marketing text",
            "Claims could not be read.",
            review=True,
        )
    # Catch high-risk terms missed by semantic grouping, without turning OCR
    # alone into a confirmed claim or counting an already observed phrase twice.
    for line in c.result.ocr.lines:
        s = canonical(line.text)
        if not s:
            continue
        for rule, regex in (("3.2", MEDICAL), ("3.2", CLINICAL), ("3.3", ABSOLUTE)):
            found = regex.findall(line.text)
            if any(
                not any(
                    canonical(term) in known and (s in known or known in s)
                    for known in seen
                )
                for term in found
            ):
                c.add(
                    rule,
                    "VERIFY_CLAIM_CONTEXT",
                    "claims",
                    "Inspect the complete wording",
                    "OCR saw a restricted term outside the extracted claims.",
                    observed=line.text,
                    review=True,
                    boxes=[line.box],
                )
