from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()

GOOD = {"ACTIVE", "APPROVED", "SETTLED", "CAPTURED", "APPLIED", "VERIFIED", "ISSUED", "PAID", "CLEARED"}
BAD = {"REJECTED", "LAPSED", "CANCELLED", "FAILED", "CONFIRMED", "HIGH"}


@register.filter
def inr(value):
    """Indian digit grouping: 1234567.5 -> ₹12,34,567.50"""
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError):
        return "–"
    sign = "-" if amount < 0 else ""
    whole, paise = f"{abs(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}₹{','.join([*groups, tail])}.{paise}"


@register.filter
def tone(status):
    value = str(status)
    return "good" if value in GOOD else "bad" if value in BAD else "wait"


@register.filter
def words(value):
    """DOCUMENTS_PENDING -> Documents pending"""
    if str(value) == "FNOL":  # industry shorthand a customer would not know
        return "Reported"
    return str(value).replace("_", " ").capitalize()
