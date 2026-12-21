"""Compare OCR glyph heights in original-image pixels, not nominal font points."""

import re
from decimal import Decimal
from statistics import median

from app.extraction.ocr import Box
from app.validation.report import Checks, Measurement


def inside(box: Box, region: Box) -> bool:
    return region.x <= box.x + box.w / 2 <= region.x + region.w and (
        region.y <= box.y + box.h / 2 <= region.y + region.h
    )


def reference(c: Checks) -> float | None:
    ocr = c.result.ocr
    regions = c.boxes("ingredients")
    headings = [
        line.box
        for line in ocr.lines
        if re.fullmatch(r"ingredients?:?", line.text.strip(), re.I)
    ]
    plain = []
    for line in ocr.lines:
        if headings and not any(
            0 < line.box.y - h.y < 16 * max(h.h, line.box.h)
            and abs(line.box.x - h.x) <= max(0.04, h.w)
            for h in headings
        ):
            continue
        words = [w for w in line.words if any(inside(w.box, b) for b in regions)]
        if len(words) < 2:
            continue
        for word in words:
            token = word.text.strip(".,;()")
            if not token or not token[0].isupper() or len(token) < 2:
                continue
            if re.search("[gjpqy,;()]", word.text):
                continue
            if (word.confidence or 0) >= 60:
                plain.append(word.box.h * ocr.height)
    if len(plain) < 2 or max(plain) > 1.35 * min(plain):
        return None
    return median(plain)


def targets(c: Checks, key: str):
    ocr = c.result.ocr
    boxes = c.boxes(key)
    amounts = {Decimal(row.amount) for row in c.rows(key) if row.amount}
    fallback = []
    matches = []
    for line in ocr.lines:
        for w in line.words:
            number = re.fullmatch(
                r"(?:₹|rs\.?)?(\d+(?:,\d{3})*(?:\.\d+)?)(?:ml|kg|g|l)?", w.text, re.I
            )
            if not number or Decimal(number[1].replace(",", "")) not in amounts:
                continue
            if any(inside(w.box, b) for b in boxes):
                matches.append(w)
            elif key == "mrp" and "." in number[1] and not boxes:
                fallback.append(w)
    if len(fallback) == 1 and not matches:
        return fallback
    return matches


def prominence(c: Checks):
    baseline = reference(c)
    for key in ("mrp", "net_quantity"):
        if not c.rows(key):
            continue
        words = targets(c, key)
        if not baseline or not words:
            c.add(
                "2.1",
                "VERIFY_TYPE_SIZE",
                key,
                "At least ingredient text size",
                "Insufficient comparable digit and ingredient boxes.",
                review=True,
            )
            continue
        for w in words:
            height = w.box.h * c.result.ocr.height
            c.measurements.append(
                Measurement(
                    field=key,
                    box=w.box,
                    glyph_px=round(height, 2),
                    ingredient_px=round(baseline, 2),
                )
            )
            # OCR edges are quantized. A marginal difference needs a human.
            if height >= baseline - 0.5:
                continue
            uncertain = (
                height / baseline > 0.80 or (w.confidence or 0) < 50 or baseline < 5
            )
            c.add(
                "2.1",
                "VERIFY_TYPE_SIZE" if uncertain else "SMALL_TYPE",
                key,
                f"At least {baseline:.1f} px (ingredient reference)",
                "Compare visible numeral height with ingredient capitals.",
                observed=f"{w.text} · {height:.1f} px",
                boxes=[w.box],
                review=uncertain,
            )
