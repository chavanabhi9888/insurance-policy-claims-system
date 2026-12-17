"""Illustrative, fictional rating data. Idempotent loader used by the seed command and tests."""

from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import AddOn, AddOnBasis, Product, ProductLine, RateRule, RateTable

MOTOR_CODE = "private-car"
HEALTH_CODE = "family-health"

# (factor, key, min, max, value); bounds are inclusive, None means open ended
MOTOR_RULES = [
    ("DEPRECIATION", "", 0, 5, "5"),  # banded on vehicle age in months
    ("DEPRECIATION", "", 6, 11, "15"),
    ("DEPRECIATION", "", 12, 23, "20"),
    ("DEPRECIATION", "", 24, 35, "30"),
    ("DEPRECIATION", "", 36, 47, "40"),
    ("DEPRECIATION", "", 48, 59, "50"),
    ("DEPRECIATION", "", 60, None, "60"),
    ("OD_RATE", "A", 0, 4, "3.127"),  # % of IDV, banded on age in years
    ("OD_RATE", "A", 5, 9, "3.283"),
    ("OD_RATE", "A", 10, None, "3.362"),
    ("OD_RATE", "B", 0, 4, "3.039"),
    ("OD_RATE", "B", 5, 9, "3.191"),
    ("OD_RATE", "B", 10, None, "3.267"),
    ("TP_PREMIUM", "", 0, 1000, "2094"),  # banded on engine cc
    ("TP_PREMIUM", "", 1001, 1500, "3416"),
    ("TP_PREMIUM", "", 1501, None, "7897"),
    ("NCB", "", 0, 0, "0"),  # % discount on own damage by claim-free years
    ("NCB", "", 1, 1, "20"),
    ("NCB", "", 2, 2, "25"),
    ("NCB", "", 3, 3, "35"),
    ("NCB", "", 4, 4, "45"),
    ("NCB", "", 5, None, "50"),
    ("IDV_TOLERANCE", "", None, None, "10"),
    ("GST", "", None, None, "18"),
    *[
        ("ZONE_A_CITY", city, None, None, "1")
        for city in ("mumbai", "delhi", "bengaluru", "chennai", "kolkata", "hyderabad", "pune", "ahmedabad")
    ],
]

HEALTH_RULES = [
    ("BASE_PREMIUM", "", 0, 17, "3200"),  # per member for the base sum insured, by age
    ("BASE_PREMIUM", "", 18, 35, "6500"),
    ("BASE_PREMIUM", "", 36, 45, "8900"),
    ("BASE_PREMIUM", "", 46, 55, "13500"),
    ("BASE_PREMIUM", "", 56, 60, "19800"),
    ("BASE_PREMIUM", "", 61, 99, "28500"),
    ("SI_FACTOR", "300000", None, None, "0.80"),
    ("SI_FACTOR", "500000", None, None, "1.00"),
    ("SI_FACTOR", "1000000", None, None, "1.45"),
    ("SI_FACTOR", "2500000", None, None, "2.10"),
    ("TIER_FACTOR", "1", None, None, "1.15"),
    ("TIER_FACTOR", "2", None, None, "1.00"),
    ("TIER_FACTOR", "3", None, None, "0.90"),
    ("FLOATER_DISCOUNT", "", 1, 1, "0"),  # % off every member except the eldest, by family size
    ("FLOATER_DISCOUNT", "", 2, 3, "25"),
    ("FLOATER_DISCOUNT", "", 4, None, "35"),
    ("GST", "", None, None, "0"),  # individual health premium: nil rated; change here if law changes
    *[("CITY_TIER", city, None, None, "1") for city in ("mumbai", "delhi", "bengaluru", "chennai")],
    *[
        ("CITY_TIER", city, None, None, "2")
        for city in ("kolkata", "hyderabad", "pune", "ahmedabad", "jaipur", "lucknow", "nagpur", "indore")
    ],
]

MOTOR_ADDONS = [
    ("ZERO_DEP", "Zero depreciation", AddOnBasis.PERCENT_SUM_INSURED, "0.45", 5),
    ("ENGINE_PROTECT", "Engine protect", AddOnBasis.PERCENT_SUM_INSURED, "0.12", 10),
    ("RSA", "Roadside assistance", AddOnBasis.FLAT, "199", None),
]
HEALTH_ADDONS = [
    ("CRITICAL_ILLNESS", "Critical illness cover", AddOnBasis.PERCENT_BASE, "12", None),
    ("HOSPITAL_CASH", "Daily hospital cash", AddOnBasis.FLAT, "550", None),
]


def _load(code, name, line, rules, addons) -> Product:
    product, _ = Product.objects.get_or_create(code=code, defaults={"name": name, "line": line})
    for addon_code, addon_name, basis, rate, max_age in addons:
        AddOn.objects.get_or_create(
            product=product,
            code=addon_code,
            defaults={"name": addon_name, "basis": basis, "rate": Decimal(rate), "max_vehicle_age": max_age},
        )
    table, created = RateTable.objects.get_or_create(
        product=product, version=1, defaults={"effective_from": timezone.localdate().replace(year=2020)}
    )
    if created:
        RateRule.objects.bulk_create(
            RateRule(table=table, factor=f, key=k, min_value=lo, max_value=hi, value=Decimal(v))
            for f, k, lo, hi, v in rules
        )
    return product


@transaction.atomic
def load_catalogue() -> tuple[Product, Product]:
    return (
        _load(MOTOR_CODE, "Private Car Package Policy", ProductLine.MOTOR, MOTOR_RULES, MOTOR_ADDONS),
        _load(HEALTH_CODE, "Family Health Floater", ProductLine.HEALTH, HEALTH_RULES, HEALTH_ADDONS),
    )
