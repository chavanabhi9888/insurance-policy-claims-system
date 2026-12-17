from decimal import Decimal

from apps.common.money import ZERO, percent_of, to_money

from .types import AddOnSpec, PremiumLine, PremiumResult, RatingError


def select_addons(codes, catalogue: dict[str, AddOnSpec]) -> list[AddOnSpec]:
    if len(set(codes)) != len(codes):
        raise RatingError("Duplicate add-on selected.")
    unknown = [c for c in codes if c not in catalogue]
    if unknown:
        raise RatingError(f"Unknown add-on(s): {', '.join(sorted(unknown))}.")
    return [catalogue[c] for c in codes]


def addon_amount(spec: AddOnSpec, *, sum_insured: Decimal, base: Decimal, units: int = 1) -> Decimal:
    if spec.basis == "FLAT":
        return to_money(spec.rate * units)
    if spec.basis == "PERCENT_SUM_INSURED":
        return percent_of(sum_insured, spec.rate)
    if spec.basis == "PERCENT_BASE":
        return percent_of(base, spec.rate)
    raise RatingError(f"Unsupported add-on basis {spec.basis}.")


def build_result(
    sum_insured: Decimal, lines: list[PremiumLine], tax_rate: Decimal, factors: dict
) -> PremiumResult:
    net = sum((line.amount for line in lines), ZERO)
    tax = percent_of(net, tax_rate)
    return PremiumResult(
        sum_insured=to_money(sum_insured),
        lines=tuple(lines),
        net_premium=net,
        tax_rate=tax_rate,
        tax_amount=tax,
        total_premium=net + tax,
        factors=factors,
    )
