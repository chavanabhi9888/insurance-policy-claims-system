from datetime import date
from decimal import Decimal

from apps.common.dates import completed_years
from apps.common.money import HUNDRED, ZERO, to_money

from .common import addon_amount, build_result, select_addons
from .types import AddOnSpec, HealthRisk, PremiumLine, PremiumResult, RateBook, RatingError

MAX_MEMBERS = 8


def price_health(
    risk: HealthRisk, book: RateBook, addons: dict[str, AddOnSpec], as_of: date
) -> PremiumResult:
    if not 1 <= len(risk.members) <= MAX_MEMBERS:
        raise RatingError(f"A policy covers 1 to {MAX_MEMBERS} members.")
    if any(m.date_of_birth > as_of for m in risk.members):
        raise RatingError("Date of birth cannot be in the future.")
    ages = [completed_years(m.date_of_birth, as_of) for m in risk.members]
    if max(ages) < 18:
        raise RatingError("At least one adult member is required.")

    si_key = str(int(risk.sum_insured))
    si_factor = book.find("SI_FACTOR", key=si_key)
    if si_factor is None:
        raise RatingError(f"Sum insured {si_key} is not offered.")

    tier_value = book.find("CITY_TIER", key=risk.city.strip().lower())
    tier = str(int(tier_value)) if tier_value is not None else "3"
    tier_factor = book.get("TIER_FACTOR", key=tier)
    discount = book.get("FLOATER_DISCOUNT", at=len(risk.members))

    eldest = ages.index(max(ages))
    lines: list[PremiumLine] = []
    for index, (member, age) in enumerate(zip(risk.members, ages, strict=True)):
        amount = book.get("BASE_PREMIUM", at=age) * si_factor * tier_factor
        if index != eldest:
            amount = amount * (HUNDRED - discount) / HUNDRED
        lines.append(
            PremiumLine(f"MEMBER_{index + 1}", f"{member.relation.title()} (age {age})", to_money(amount))
        )

    base: Decimal = sum((line.amount for line in lines), ZERO)
    for spec in select_addons(risk.addons, addons):
        amount = addon_amount(spec, sum_insured=risk.sum_insured, base=base, units=len(risk.members))
        lines.append(PremiumLine(spec.code, spec.name, amount))

    return build_result(
        risk.sum_insured,
        lines,
        book.get("GST"),
        {"city_tier": tier, "eldest_age": max(ages), "members": len(risk.members)},
    )
