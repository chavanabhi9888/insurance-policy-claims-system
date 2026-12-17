"""All rupee arithmetic is Decimal, rounded half-up to paise in one place."""

from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0.00")
PAISA = Decimal("0.01")
HUNDRED = Decimal("100")


def to_money(value) -> Decimal:
    if isinstance(value, float):
        raise TypeError("float is not allowed for money; pass Decimal, int or str")
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


def percent_of(amount: Decimal, percent: Decimal) -> Decimal:
    return to_money(amount * percent / HUNDRED)
