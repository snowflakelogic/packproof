import re
from decimal import Decimal

from app.extraction.evidence import Reading
from app.validation.report import Checks

MONTH = (
    r"(?:0?[1-9]|1[0-2]|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?)"
)
DATE = re.compile(rf"(?<!\w){MONTH}[\s./-]+(?:\d{{4}}|\d{{2}})(?!\w)", re.I)
BATCH = r"\bbatch\s+no\."
EXPIRY = r"\b(?:use\s+before|expiry)\b"
PRICE = re.compile(
    r"(?:\bMRP\s*:?\s*Rs\.?\s*|(?:\bMRP\s*:?\s*)?₹\s*)\d+(?:,\d{3})*(?:\.\d{1,2})?(?![\d.])",
    re.I,
)
TAX = "inclusive of all taxes"
CONTACT = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?<!\d)(?:\+?\d[ ()-]*){7,15}(?!\d)", re.I
)


def context(c: Checks, row: Reading) -> str:
    texts = [row.raw or ""]
    for line in c.result.ocr.lines:
        if any(
            line.box.y <= e.box.y + e.box.h / 2 <= line.box.y + line.box.h
            and line.box.x <= e.box.x + e.box.w / 2 <= line.box.x + line.box.w
            for e in row.evidence
        ):
            texts.append(line.text)
    return "\n".join(texts)


def check_amounts(c: Checks):
    p = c.master
    for rule, key, label in (
        ("1.2", "net_quantity", "Amount and unit"),
        ("1.3", "mrp", "MRP Rs X or ₹X"),
    ):
        qty = key == "net_quantity"
        expected = label
        if p:
            expected = (
                f"{p.net_quantity_value:g} {p.net_quantity_unit}"
                if qty
                else f"MRP Rs {p.mrp_inr:.2f}"
            )
        if c.missing(rule, key, expected):
            continue
        rows = c.rows(key)
        amounts = {(Decimal(row.amount), row.unit) for row in rows if row.amount}
        if len(amounts) > 1 or any(r.status == "conflicting" for r in rows):
            alternatives = [s for r in rows for s in r.alternatives]
            c.add(
                rule,
                "CONFLICTING_" + key.upper(),
                key,
                expected,
                "Copies or extraction sources disagree. Compare every visible value.",
                observed=" | ".join(dict.fromkeys([c.text(key), *alternatives])),
                review=len(amounts) < 2 or not all(r.evidence for r in rows),
            )
            continue
        for r in rows:
            if (
                not r.amount
                or Decimal(r.amount) <= 0
                or (not qty and not PRICE.search(context(c, r)))
            ):
                c.add(
                    rule,
                    "INVALID_" + key.upper(),
                    key,
                    expected,
                    "Check the printed amount, unit or price notation.",
                    review=c.uncertain(key),
                )
                break
            if p and (
                (Decimal(r.amount), r.unit)
                != (
                    (p.net_quantity_value, p.net_quantity_unit)
                    if qty
                    else (p.mrp_inr, "INR")
                )
            ):
                c.add(
                    rule,
                    key.upper() + "_MISMATCH",
                    key,
                    expected,
                    f"Printed value differs from {p.product_code}.",
                    review=c.uncertain(key) or not r.evidence,
                )
                break
            if p and qty:
                kind = p.product_name.casefold()
                solid = re.search(r"\b(cream|gel|solid|bar|powder|balm)\b", kind)
                liquid = re.search(r"\b(oil|shampoo|serum|liquid|toner)\b", kind)
                if (solid and r.unit not in ("g", "kg")) or (
                    liquid and not solid and r.unit not in ("ml", "l")
                ):
                    c.add(
                        rule,
                        "UNIT_CATEGORY",
                        key,
                        "g or kg" if solid else "ml or l",
                        "Check whether the unit suits the product form.",
                        review=True,
                    )
                    break


def tax(c: Checks):
    key = "tax_declaration"
    hint = next(
        (line.text for line in c.result.ocr.lines if "taxes" in line.text.lower()), ""
    )
    if c.missing("1.4", key, "Inclusive of all taxes next to MRP", hint=hint):
        return
    if not all(
        re.search(r"(?<!not )\b" + TAX + r"\b", " ".join(r.raw.casefold().split()))
        for r in c.rows(key)
    ):
        c.add(
            "1.4",
            "TAX_WORDING",
            key,
            TAX,
            "Check tax declaration wording.",
            review=c.uncertain(key),
        )
        return
    prices, taxes = c.boxes("mrp"), c.boxes(key)
    if not prices or not taxes:
        c.add(
            "1.4",
            "VERIFY_TAX_POSITION",
            key,
            "Next to MRP",
            "OCR did not locate both declarations.",
            review=True,
        )
        return

    def close(p, t):
        height = max(p.h, t.h)
        gap = max(t.x - p.x - p.w, p.x - t.x - t.w, 0)
        return (
            abs(p.y - t.y) <= height * 2.2
            and gap * c.result.ocr.width <= height * c.result.ocr.height * 5
        )

    if not all(any(close(p, t) for t in taxes) for p in prices):
        c.add(
            "1.4",
            "TAX_POSITION",
            key,
            "Next to every MRP",
            "Tax wording appears separated from the printed price.",
            boxes=prices + taxes,
            review=c.uncertain(key),
        )


def dates(c: Checks):
    for rule, key, label, pattern in (
        ("1.5", "batch_number", "Batch No. and identifier", BATCH),
        (
            "1.6",
            "manufacturing_date",
            "Manufacturing month and year",
            r"\bmfg\.?\s*date",
        ),
        ("1.7", "expiry", "Use before or Expiry with month and year", EXPIRY),
    ):
        hint = next(
            (
                line.text
                for line in c.result.ocr.lines
                if re.search(pattern, line.text, re.I)
            ),
            "",
        )
        if c.missing(rule, key, label, hint=hint):
            continue
        for row in c.rows(key):
            s = context(c, row)
            if key == "batch_number":
                value = re.sub(
                    r"^batch\s*(?:number|no\.?)?\s*[:#-]?\s*", "", row.raw, flags=re.I
                )
                valid = bool(re.search(r"[a-z0-9]", value, re.I))
            else:
                valid = bool(DATE.search(row.raw))
            if not valid:
                c.add(
                    rule,
                    "INVALID_" + key.upper(),
                    key,
                    label,
                    "The printed value is incomplete or malformed.",
                    review=c.uncertain(key),
                )
            elif key != "manufacturing_date" and not re.search(pattern, s, re.I):
                c.add(
                    rule,
                    "LABEL_" + key.upper(),
                    key,
                    label,
                    "Required label could not be verified beside the value.",
                    observed=s,
                    review=c.uncertain(key) or not row.evidence,
                )


def manufacturer(c: Checks):
    name = "manufacturer_name"
    address = "manufacturer_address"
    expected = "Manufacturer name, complete address and six-digit PIN"
    text = c.text(address)
    has_name = bool(c.rows(name)) and not re.search("marketed by", c.text(name), re.I)
    locations = [
        r
        for r in c.rows(address)
        if r.normalized and not re.search(r"\bmarketed by\b", r.raw, re.I)
    ]
    pins = [
        r
        for r in c.rows("pin_code")
        if r.normalized and re.fullmatch(r"[1-9]\d{5}", r.raw.strip())
    ]
    pin_present = pins or any(re.search(r"\b[1-9]\d{5}\b", r.raw) for r in locations)
    missing = []
    if not has_name:
        missing.append("manufacturer name")
    if not locations:
        missing.append("manufacturing address")
    if not pin_present:
        missing.append("PIN")
    if missing:
        uncertain = any(c.uncertain(k) for k in [name, address, "pin_code"])
        only_marketer = (
            not has_name
            and re.search(r"\bmarketed by\b", text, re.I)
            and not re.search(r"manufactured by", c.result.ocr.raw_text, re.I)
        )
        c.add(
            "1.8",
            "MANUFACTURER_INCOMPLETE",
            address,
            expected,
            "Missing " + ", ".join(missing) + ". A marketer alone is insufficient.",
            observed=" | ".join(filter(None, [c.text(name), text, c.text("pin_code")]))
            or "No manufacturer details",
            review=uncertain and not only_marketer,
            boxes=c.boxes(name) + c.boxes(address),
        )
    elif len(re.findall(r"\b\w+\b", text)) < 4 or len({r.raw for r in pins}) > 1:
        c.add(
            "1.8",
            "VERIFY_ADDRESS",
            address,
            expected,
            "Check completeness and PIN attribution.",
            review=True,
        )
    key = "manufacturing_licence"
    if not c.missing("1.9", key, "Manufacturing licence number"):
        if not any(re.search(r"\d", r.raw) for r in c.rows(key)):
            c.add(
                "1.9",
                "INVALID_LICENCE",
                key,
                "Licence identifier containing a number",
                "A licence label alone is insufficient.",
                review=c.uncertain(key),
            )


def declarations(c: Checks):
    check_amounts(c)
    tax(c)
    dates(c)
    manufacturer(c)
    key = "customer_care"
    label = "Customer care email or phone"
    hint = next(
        (line.text for line in c.result.ocr.lines if CONTACT.search(line.text)), ""
    )
    if not c.missing("1.10", key, label, hint=hint):
        care = c.text(key)
        if not CONTACT.search(care):
            c.add(
                "1.10",
                "INVALID_CUSTOMER_CARE",
                key,
                label,
                "Neither contact format was recognized.",
                review=c.uncertain(key),
            )
    for field in ("directions", "cautions"):
        if not c.missing("1.12", field, field.capitalize() + " body text"):
            if not re.sub(
                r"(?i)\b(?:directions|for use|cautions?|warnings?)\b|\W",
                "",
                c.text(field),
            ):
                c.add(
                    "1.12",
                    "EMPTY_" + field.upper(),
                    field,
                    "Instructions beyond a heading",
                    "Only a section label was found.",
                    review=c.uncertain(field),
                )
