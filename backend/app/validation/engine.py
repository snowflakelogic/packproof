from app.catalog import ProductDetail
from app.extraction.service import Result
from app.validation.claims import claims
from app.validation.declarations import declarations
from app.validation.prominence import prominence
from app.validation.report import Checks, Report
from app.validation.text import headings, identity, ingredients


def validate(result: Result, products: list[ProductDetail], selected: str) -> Report:
    checks = Checks(result, products, selected)
    identity(checks)
    declarations(checks)
    ingredients(checks)
    prominence(checks)
    headings(checks)
    claims(checks)
    return checks.report()
