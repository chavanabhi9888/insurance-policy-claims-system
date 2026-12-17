"""Bridge between stored JSON risk inputs and the pure engine."""

from datetime import date
from decimal import Decimal

from apps.common.exceptions import DomainError
from apps.products import selectors as product_selectors
from apps.products.models import ProductLine

from .engine import HealthRisk, Member, MotorRisk, PremiumResult, RatingError, price_health, price_motor


def _motor_risk(data: dict) -> MotorRisk:
    declared = data.get("declared_idv")
    return MotorRisk(
        ex_showroom_price=Decimal(data["ex_showroom_price"]),
        engine_cc=int(data["engine_cc"]),
        registration_date=date.fromisoformat(data["registration_date"]),
        city=data["city"],
        ncb_years=int(data.get("ncb_years", 0)),
        declared_idv=Decimal(declared) if declared else None,
        addons=tuple(data.get("addons", [])),
    )


def _health_risk(data: dict) -> HealthRisk:
    return HealthRisk(
        members=tuple(Member(m["relation"], date.fromisoformat(m["date_of_birth"])) for m in data["members"]),
        sum_insured=Decimal(data["sum_insured"]),
        city=data["city"],
        addons=tuple(data.get("addons", [])),
    )


def rate(product, rate_table, inputs: dict, as_of: date) -> PremiumResult:
    book = product_selectors.rate_book(rate_table)
    addons = product_selectors.addon_specs(product)
    try:
        if product.line == ProductLine.MOTOR:
            return price_motor(_motor_risk(inputs), book, addons, as_of)
        return price_health(_health_risk(inputs), book, addons, as_of)
    except RatingError as exc:
        raise DomainError(str(exc), code="rating_error") from exc
