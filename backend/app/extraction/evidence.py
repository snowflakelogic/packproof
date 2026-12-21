"""Align verbatim readings with OCR spans. No master data or business rules."""

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from rapidfuzz.fuzz import ratio

from app.extraction.gemini import FIELDS, Transcript
from app.extraction.ocr import OCR, Box, Line, Word, bounds, confidence

Status = Literal["extracted", "missing", "unreadable", "ambiguous", "conflicting"]
QUANTITY = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(ml|kg|g|l)\b", re.I)
PRICE = re.compile(
    r"(?:\bM\.?R\.?P\.?\s*:?\s*(?:Rs\.?|₹|INR)?|₹)\s*(\d+(?:,\d{3})*(?:\.\d+)?)\b", re.I
)


class Evidence(BaseModel):
    text: str
    box: Box
    confidence: float | None


class Reading(BaseModel):
    field: str
    raw: str | None
    normalized: str | None
    source: Literal["gemini", "ocr", "both", "none"]
    status: Status
    amount: str | None = None
    unit: str | None = None
    evidence: list[Evidence] = []
    alternatives: list[str] = []
    reason: str | None = None


def normalized(key: str, text: str) -> tuple[str, str | None, str | None]:
    clean = " ".join(text.split())
    if key == "net_quantity" and (m := QUANTITY.search(clean)):
        n = format(Decimal(m[1]), "f")
        return f"{n} {m[2].lower()}", n, m[2].lower()
    if key == "mrp":
        m = PRICE.search(clean) or re.fullmatch(
            r"(?:Rs\.?\s*)?(\d+(?:\.\d+)?)", clean, re.I
        )
        if m:
            n = format(Decimal(m[1].replace(",", "")), "f")
            return n, n, "INR"
    return clean, None, None


def key_text(text: str) -> str:
    return re.sub(r"[^\w%+]", "", text.casefold())


def adjacent(line: Line, other: Line) -> bool:
    gap = other.box.y - line.box.y
    return abs(line.box.x - other.box.x) < 0.04 and 0 < gap <= line.box.h * 2.7


def sequences(lines: list[Line]):
    """Include wrapped text only where nearby lines start in the same column."""
    for i, line in enumerate(lines):
        chain = [(i, line)]
        for j, other in enumerate(lines[i + 1 : i + 12], i + 1):
            if adjacent(chain[-1][1], other):
                chain.append((j, other))
                if len(chain) == 4:
                    break
        yield [(idx, w) for idx, row in chain for w in row.words], len(line.words)


def locate(target: str, groups) -> tuple[list[Evidence], bool]:
    needle = key_text(target)
    if not needle:
        return [], False
    # Short names and standalone numbers need exact matches.
    floor = 100 if len(needle) < 8 or needle.isnumeric() else 88
    best = 0
    matches = []
    numbers = re.findall(r"\d+", target)
    for seq, count in groups:
        for start in range(count):
            compact = ""
            for end in range(start, min(len(seq), start + 75)):
                compact += key_text(seq[end][1].text)
                if len(compact) > 1.25 * len(needle):
                    break
                if len(compact) < 0.78 * len(needle):
                    continue
                score = ratio(compact, needle, score_cutoff=max(floor, best))
                if not score:
                    continue
                span = seq[start : end + 1]
                if re.findall(r"\d+", " ".join(w.text for _, w in span)) != numbers:
                    continue
                if score > best:
                    best = score
                    matches = []
                if len(matches) < 8:
                    matches.append(span)
                if score == 100:
                    break
    hits = []
    used = set()
    for span in matches:
        if any(id(word) in used for _, word in span):
            continue
        rows: dict[int, list[Word]] = {}
        for index, word in span:
            rows.setdefault(index, []).append(word)
            used.add(id(word))
        for words in rows.values():
            hits.append(
                Evidence(
                    text=" ".join(w.text for w in words),
                    confidence=confidence(words),
                    box=bounds(words),
                )
            )
    return hits, best == 100


def candidates(ocr: OCR) -> dict[str, list[str]]:
    """Independent anchored readings for comparison and degraded operation."""
    values = {k: [] for k in FIELDS}
    for i, line in enumerate(ocr.lines):
        s = line.text
        for name, pattern in (("mrp", PRICE), ("net_quantity", QUANTITY)):
            for match in pattern.finditer(s):
                if match[0] not in values[name]:
                    values[name].append(match[0])
        for field, pattern in (
            ("batch_number", r"batch\s*(no|number)"),
            ("manufacturing_date", r"(mfg\.?|manufacturing)\s*date"),
            ("expiry", r"(use before|expir[ye])"),
            ("manufacturing_licence", r"(m\wg|manufacturing)\.?\s*lic"),
            ("customer_care", r"customer\s*care"),
        ):
            if re.match(pattern, s, re.I):
                values[field].append(s)
        if re.fullmatch("ingredients?:?", s, re.I):
            prior = line
            parts = []
            for row in ocr.lines[i + 1 : i + 16]:
                if not adjacent(prior, row):
                    continue
                if row.text.isupper() and not row.text.endswith(","):
                    break
                parts.append(row.text)
                prior = row
                if row.text.endswith("."):
                    break
            values["ingredients"] = [
                t.strip()
                for t in re.split("[,;]", " ".join(parts).rstrip("."))
                if t.strip()
            ]
    return values


def signature(field: str, text: str):
    plain, n, unit = normalized(field, text)
    return (Decimal(n), unit) if n else key_text(plain)


def marketer_only(field: str, text: str, ocr: OCR) -> bool:
    if field not in {"manufacturer_name", "manufacturer_address", "pin_code"}:
        return False
    if re.search(r"\bmarketed by\b", text, re.I):
        return True
    rows = [row.text for row in ocr.lines if key_text(text) in key_text(row.text)]
    return bool(rows) and all(re.search(r"\bmarketed by\b", s, re.I) for s in rows)


def isolate_title(text: str, ocr: OCR, groups):
    # A separate wordmark is sometimes prefixed to the title by the model.
    first, _, suffix = text.partition(" ")
    if not suffix or not first.isupper():
        return None
    matches, exact = locate(suffix, groups)
    if (
        exact
        and matches
        and any(
            key_text(line.text) == key_text(first)
            and line.box.y + 3 * line.box.h < matches[0].box.y
            and line.box.h < matches[0].box.h
            for line in ocr.lines
        )
    ):
        return suffix, matches
    return None


def reconcile(ocr: OCR, transcript: Transcript | None) -> list[Reading]:
    groups = list(sequences(ocr.lines))
    independent = candidates(ocr)
    readings = []
    for field in FIELDS:
        local = independent[field]
        printed = getattr(transcript, field) if transcript else []
        readings_for_field = printed or local
        mismatch = False
        if field in ("net_quantity", "mrp"):
            mismatch = len({signature(field, t) for t in printed + local}) > 1
        if field == "ingredients" and printed and local:
            mismatch = list(map(key_text, printed)) != list(map(key_text, local))
        if not readings_for_field:
            state = "missing"
            if not transcript or not ocr.lines or field in transcript.unreadable:
                state = "unreadable"
            elif field in transcript.ambiguous:
                state = "ambiguous"
            readings.append(
                Reading(
                    field=field,
                    raw=None,
                    normalized=None,
                    status=state,
                    source="gemini" if transcript else "none",
                    reason="No visible value reported"
                    if state == "missing"
                    else "No reliable reading",
                )
            )
            continue
        for i, text in enumerate(readings_for_field):
            hits, exact = locate(text, groups)
            plain, n, unit = normalized(field, text)
            title = (
                isolate_title(text, ocr, groups)
                if field == "product_name" and not exact
                else None
            )
            if title:
                plain, hits = title
            item = Reading(
                field=field,
                raw=text,
                normalized=plain,
                amount=n,
                unit=unit,
                source=("both" if hits else "gemini") if printed else "ocr",
                status="extracted",
                evidence=hits,
            )
            if marketer_only(field, text, ocr):
                item.status = "conflicting"
                item.normalized = None
                item.reason = (
                    "Text belongs to a marketing block. Verify manufacturer separately."
                )
            elif title:
                item.status = "ambiguous"
                item.reason = "Possible brand above title. Verify shorter reading."
            elif mismatch or (transcript and not printed):
                item.status = "conflicting"
                item.reason = "Different readings or order across sources or panels"
                if not i:
                    item.alternatives = local
            elif not transcript:
                item.status = "ambiguous"
                item.reason = "OCR only"
            elif field in transcript.unreadable:
                item.status = "unreadable"
                item.reason = "Model reported illegible text"
            elif (
                not exact
                or field in transcript.ambiguous
                or (field in ("net_quantity", "mrp") and not n)
                or any(h.confidence is None or h.confidence < 65 for h in hits)
            ):
                item.status = "ambiguous"
                item.reason = (
                    "No matching OCR span"
                    if not hits
                    else "Check transcription against image"
                )
            readings.append(item)
    return readings
