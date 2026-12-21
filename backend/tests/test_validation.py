from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFont
from test_extraction import CONFIG, sample
from test_matching import product

from app.extraction.evidence import reconcile
from app.extraction.gemini import Transcript
from app.extraction.ocr import OCR, read_tsv, recognize
from app.extraction.service import Result
from app.validation.engine import validate
from app.validation.report import RULES

DATA = dict(
    product_name=["Sea Mist Face Serum"],
    variant=["with Zinc"],
    mrp=["MRP Rs 200.00"],
    net_quantity=["30 ml"],
    tax_declaration=["Inclusive of all taxes"],
    batch_number=["Batch No. Z19"],
    manufacturing_date=["Mfg. Date 04/2026"],
    expiry=["Expiry 05/2028"],
    manufacturer_name=["Example Labs"],
    manufacturer_address=["Lane 1, New Town, Example City 123456"],
    pin_code=["123456"],
    manufacturing_licence=["Mfg. Lic. No. X123"],
    customer_care=["help@example.invalid"],
    directions=["Apply once daily."],
    cautions=["External use only."],
    ingredients=["Water", "Zinc", "Glycerin"],
    headings=["Ingredients", "Directions", "Caution"],
    claims=["Lightweight", "Fragrance free"],
)


def layout(*lines):
    rows = [
        f"5\t1\t1\t1\t{i}\t{j}\t{40 + j * 55}\t{20 + i * 24}\t50\t14\t93\t{word}"
        for i, line in enumerate(lines)
        for j, word in enumerate(line.split())
    ]
    return OCR(
        width=1000,
        height=1000,
        engine="fixture",
        preprocessing="none",
        raw_text="\n".join(lines),
        lines=read_tsv("header\n" + "\n".join(rows), 1000, 1000),
    )


def check(*, master=None, partial=False, **edits):
    transcript = Transcript(**sample(**{**DATA, **edits}))
    text = [
        s
        for k, v in transcript.model_dump().items()
        if k not in ("unreadable", "ambiguous", "ingredients", "headings")
        for s in v
    ]
    text += sorted(transcript.headings, key=lambda s: s == "Ingredients")
    if transcript.ingredients:
        text += [", ".join(transcript.ingredients) + "."]
    source = layout(*text)
    if partial:
        transcript = None
    result = Result(
        ocr=source,
        transcript=transcript,
        tokens=None,
        fields=reconcile(source, transcript),
    )
    return validate(result, [master or product()], "TA")


def issues(report):
    return [f for f in report.findings if f.level == "issue"]


@pytest.mark.parametrize(
    ("key", "rule"),
    [
        ("product_name", "1.1"),
        ("net_quantity", "1.2"),
        ("mrp", "1.3"),
        ("tax_declaration", "1.4"),
        ("batch_number", "1.5"),
        ("manufacturing_date", "1.6"),
        ("expiry", "1.7"),
        ("manufacturer_name", "1.8"),
        ("manufacturer_address", "1.8"),
        ("manufacturing_licence", "1.9"),
        ("customer_care", "1.10"),
        ("ingredients", "1.11"),
        ("directions", "1.12"),
        ("cautions", "1.12"),
    ],
)
def test_missing(key, rule):
    report = check(**{key: []})
    assert any(
        f.rule == rule and f.expected and f.observed and f.detail
        for f in issues(report)
    )


@pytest.mark.parametrize(
    ("key", "value", "rule"),
    [
        ("net_quantity", "30 g", "1.2"),
        ("net_quantity", "40 ml", "1.2"),
        ("net_quantity", "30", "1.2"),
        ("mrp", "MRP Rs 20.00", "1.3"),
        ("mrp", "Rs 200", "1.3"),
        ("batch_number", "Batch No.", "1.5"),
        ("batch_number", "Lot 0", "1.5"),
        ("expiry", "EXP 05/2028", "1.7"),
        ("expiry", "Expiry 00/2028", "1.7"),
        ("manufacturing_date", "13/2025", "1.6"),
        ("manufacturer_address", "Town", "1.8"),
        ("manufacturing_licence", "Mfg. Lic. No.", "1.9"),
        ("customer_care", "Call us", "1.10"),
        ("directions", "Directions:", "1.12"),
        ("tax_declaration", "Includes tax", "1.4"),
        ("tax_declaration", "Not inclusive of all taxes", "1.4"),
    ],
)
def test_invalid(key, value, rule):
    report = check(**{key: [value]})
    assert any(f.rule == rule for f in report.findings)


def test_valid_variants_and_order():
    assert not issues(
        check(
            mrp=["₹200"],
            customer_care=["+91 1234567890"],
            expiry=["Use before May 2028"],
            claims=["Free of fragrance"],
        )
    )
    assert not issues(check())
    assert "INGREDIENT_ORDER" in {
        f.code for f in issues(check(ingredients=["Zinc", "Water", "Glycerin"]))
    }
    assert "MISSING_INGREDIENT" in {
        f.code for f in issues(check(ingredients=["Water", "Glycerin"]))
    }
    assert "EXTRA_INGREDIENT" in {
        f.code
        for f in issues(check(ingredients=["Water", "Zinc", "Silica", "Glycerin"]))
    }


def test_spelling_ingredients_name_and_heading():
    report = check(
        ingredients=["Water", "Zinc", "Glycern"],
        headings=["Directons"],
        product_name=["Sea Mist Face Serun"],
    )
    assert {f.code for f in issues(report) if f.rule == "2.2"} == {
        "PRODUCT_SPELLING",
        "INGREDIENT_SPELLING",
        "HEADING_SPELLING",
    }
    assert all(f.boxes for f in issues(report))


def test_partial_uncertain_and_multiple_values():
    partial = check(partial=True)
    assert partial.outcome == "review" and not issues(partial)
    report = check(mrp=["MRP Rs 200", "MRP Rs 220"])
    assert any(f.code == "CONFLICTING_MRP" for f in issues(report))
    report = check(ambiguous=["mrp"], mrp=["MRP Rs 220"])
    assert "mrp" in report.uncertain_fields and not issues(report)
    report = check(unreadable=["expiry"], expiry=[])
    assert not issues(report)
    assert any(f.code == "VERIFY_EXPIRY" for f in report.findings)
    report = check(unreadable=["product_name"], mrp=["MRP Rs 210"])
    assert not report.match.matched_code and not issues(report)


@pytest.mark.parametrize(
    "word",
    [
        "cure",
        "Cures",
        "treat",
        "treatment",
        "HEAL",
        "prevent",
        "disease",
        "medicine",
        "clinically proven",
    ],
)
def test_medical(word):
    assert [f.rule for f in issues(check(claims=[word + " rashes"]))] == ["3.2"]


@pytest.mark.parametrize(
    "word", ["100%", "100 %", "guaranteed", "permanent", "instant results", "miracle"]
)
def test_absolute(word):
    assert [f.rule for f in issues(check(claims=[word + " hydration"]))] == ["3.3"]


def test_claim_boundaries_and_exceptions():
    assert not any(
        f.rule in ("3.2", "3.3")
        for f in check(claims=["Secure healthy skin", "1100%", "Medicines"]).findings
    )
    assert any(f.rule == "3.1" for f in issues(check(claims=["Blocks UV rays"])))
    p = product()
    p.approved_claims[0].claim = "Clinically proven hydration"
    assert not issues(check(master=p, claims=["Clinically proven hydration"]))
    assert any(
        f.rule == "3.2"
        for f in issues(check(master=p, claims=["Clinically proven strength"]))
    )
    assert len(issues(check(claims=["100% guaranteed miracle"]))) == 1


def test_unknown_master_and_similar_claims_require_review():
    report = check(product_name=["Novel face product"], mrp=["MRP Rs 500"])
    assert report.match.matched_code is None
    assert any(f.code == "VERIFY_PRODUCT" for f in report.findings)
    assert not any(f.code == "MRP_MISMATCH" for f in report.findings)
    assert any(f.rule == "3.1" for f in check(claims=["No added fragrance"]).findings)
    assert any(
        f.code == "UNAPPROVED_CLAIM" for f in issues(check(claims=["Not lightweight"]))
    )
    assert any(
        f.code == "VERIFY_CLAIM" for f in check(claims=["Lightweight texture"]).findings
    )


def test_ocr_only_restricted_word_gets_context_review():
    report = check(cautions=["Do not use this to treat wounds."])
    assert not issues(report)
    assert any(f.code == "VERIFY_CLAIM_CONTEXT" and f.boxes for f in report.findings)


def test_weak_spelling_and_contact_cannot_be_confirmed():
    report = check(
        headings=["Directons"],
        unreadable=["headings"],
        product_name=["Sea Mist Face Serun"],
        ambiguous=["product_name"],
    )
    assert not issues(report)
    assert sum(f.rule == "2.2" for f in report.findings) == 2
    report = check(customer_care=[], directions=["Write to help@example.invalid"])
    assert any(f.rule == "1.10" and f.level == "review" for f in report.findings)


def test_equivalence_preserves_qualifiers():
    p = product()
    p.approved_claims[0].claim = "Helps reduce the look of lines"
    assert not any(
        f.rule == "3.1"
        for f in check(
            master=p, claims=["Helps to reduce the appearance of lines"]
        ).findings
    )
    for changed in (
        "Reduces the appearance of lines",
        "Unscented",
        "No added fragrance",
    ):
        assert any(
            f.rule == "3.1" and f.level == "review"
            for f in check(master=p, claims=[changed]).findings
        )


def test_missing_contact_or_pin():
    report = check(manufacturer_address=["Lane 1, New Town, Example City"], pin_code=[])
    assert any(f.rule == "1.8" for f in issues(report))
    report = check(
        manufacturer_name=[], manufacturer_address=["Marketed by Sample 123456"]
    )
    assert any(f.rule == "1.8" for f in issues(report))


def test_relative_size_and_tax_position():
    transcript = Transcript(**sample(**DATA))
    source = layout(
        "Ingredients", "Water Zinc", "30 ml", "MRP Rs 200.00", "Inclusive of all taxes"
    )
    for word in source.lines[-1].words:
        word.box.y = 0.92

    def run():
        fields = reconcile(source, transcript)
        return validate(
            Result(ocr=source, transcript=transcript, tokens=None, fields=fields),
            [product()],
            "TA",
        )

    equal = run()
    assert len(equal.rules) == len(RULES) == 17
    assert len(equal.measurements) == 2
    assert not any(f.rule == "2.1" for f in equal.findings)
    assert any(f.code == "TAX_POSITION" for f in issues(equal))
    source.lines[2].words[0].box.h = 0.006
    assert any(
        f.code == "SMALL_TYPE" and f.field == "net_quantity" for f in issues(run())
    )
    source.lines[2].words[0].box.h = 0.013
    assert any(
        f.code == "VERIFY_TYPE_SIZE" and f.level == "review" for f in run().findings
    )
    source.lines[3].words[-1].box.h = 0.006
    assert "SMALL_TYPE" in {f.code for f in issues(run())}


@pytest.mark.parametrize("label", ["MRP Rs 200.00", "MRP Rs 230.00"])
def test_unseen_single_panel_with_local_ocr(label):
    # Independent synthetic layout. No private dataset or external inference.
    image = Image.new("RGB", (850, 1100), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=29)
    values = {**DATA, "mrp": [label]}
    lines = [
        values[key][0]
        for key in (
            "product_name",
            "variant",
            "batch_number",
            "expiry",
            "manufacturing_date",
            "net_quantity",
        )
    ]
    lines += [
        label + "  Inclusive of all taxes",
        "Directions",
        "Apply once daily.",
        "Ingredients",
        "Water, Zinc, Glycerin.",
        "Caution",
        "External use only.",
        "Manufactured by Example Labs",
        "Lane 1, New Town, Example City 123456",
        "Mfg. Lic. No. X123",
        "help@example.invalid",
        "Lightweight",
        "Fragrance free",
    ]
    for index, s in enumerate(lines):
        draw.text((25, 25 + index * 53), s, fill="black", font=font)
    data = BytesIO()
    image.save(data, format="PNG")
    source = recognize(data.getvalue(), CONFIG)
    transcript = Transcript(**sample(**values))
    result = Result(
        ocr=source,
        transcript=transcript,
        fields=reconcile(source, transcript),
        tokens=None,
    )
    report = validate(result, [product()], "TA")
    assert report.match.matched_code == "TA"
    assert label in source.raw_text
    assert [f.code for f in issues(report)] == (
        ["MRP_MISMATCH"] if "230" in label else []
    )
    # Commas and descenders leave no clean baseline on this three-word list.
    assert {f.field for f in report.findings if f.code == "VERIFY_TYPE_SIZE"} == {
        "net_quantity",
        "mrp",
    }


def test_unseen_two_panel_with_reordered_sections_and_wrong_selection():
    image = Image.new("RGB", (1500, 850), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=32)
    values = {**DATA, "net_quantity": ["30 g"], "claims": ["Guaranteed hydration"]}
    for x, lines in [
        (40, ["Sea Mist Face Serum", "with Zinc", "Guaranteed hydration", "30 g"]),
        (
            700,
            [
                "Caution",
                "External use only.",
                "Ingredients",
                "Water, Zinc, Glycerin.",
                "Batch No. Z19",
                "Expiry 05/2028",
                "Mfg. Date 04/2026",
                "MRP Rs 200.00 Inclusive of all taxes",
                "Directions",
                "Apply once daily.",
                "Manufactured by Example Labs",
                "Lane 1, New Town, Example City 123456",
                "Mfg. Lic. No. X123",
                "help@example.invalid",
            ],
        ),
    ]:
        for i, line in enumerate(lines):
            draw.text((x, 30 + i * 55), line, fill="black", font=font)
    buf = BytesIO()
    image.save(buf, format="PNG")
    source = recognize(buf.getvalue(), CONFIG)
    transcript = Transcript(**sample(**values))
    data = Result(
        ocr=source,
        transcript=transcript,
        fields=reconcile(source, transcript),
        tokens=None,
    )
    report = validate(
        data, [product(), product("TB", "Sea Mist Hair Oil", "Original")], "TB"
    )
    assert (
        report.match.state == "selection_conflict" and report.match.matched_code == "TA"
    )
    assert {f.code for f in issues(report)} == {
        "ABSOLUTE_CLAIM",
        "NET_QUANTITY_MISMATCH",
    }
    assert all(f.boxes and f.boxes[0].x < 0.5 for f in issues(report))
