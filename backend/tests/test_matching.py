from app.extraction.evidence import Reading
from app.seed import parse_record
from app.validation.matching import match


def product(code="TA", name="Sea Mist Face Serum", variant="with Zinc"):
    return parse_record(
        dict(
            product_code=code,
            product_name=name,
            variant=variant,
            net_quantity="30 ml",
            mrp_inr="200",
            ingredients_in_order="Water; Zinc; Glycerin",
            approved_claims="Lightweight; Fragrance free",
        )
    )


def value(field, text):
    return Reading(
        field=field, raw=text, normalized=text, status="extracted", source="both"
    )


def test_typos_need_support_and_bad_quantity_cannot_choose_master():
    products = [product(), product("TB", "Sea Mist Hair Oil", "Original")]
    fields = {
        "product_name": [value("product_name", "Sea Mist Face Serun")],
        "net_quantity": [value("net_quantity", "30 g")],
    }
    assert match(fields, products, "TA").state == "ambiguous"
    fields["variant"] = [value("variant", "with Zinc")]
    result = match(fields, products, "TB")
    assert result.matched_code == "TA" and result.state == "selection_conflict"
    assert result.candidates[0].supports == ["variant"]


def test_duplicate_names_unknown_and_no_fallback():
    fields = {"product_name": [value("product_name", "Sea Mist Face Serum")]}
    assert match(fields, [product(), product("TB")], "TA").state == "ambiguous"
    assert match(fields, [], "TA").matched_code is None
    assert match({}, [product()], "TA").state == "unresolved"
    fields["product_name"].append(value("product_name", "Other Pack"))
    assert match(fields, [product()], "TA").state == "ambiguous"


def test_wrapped_name():
    fields = {
        "product_name": [value("product_name", "Sea Mist")],
        "variant": [value("variant", "Face Serum")],
    }
    result = match(fields, [product()], "TA")
    assert result.state == "matched" and result.candidates[0].title_similarity == 100
