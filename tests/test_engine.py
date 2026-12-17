"""Pure unit tests: hand-computed expectations, no database."""

from datetime import date
from decimal import Decimal as D

import pytest

from apps.common.dates import add_years, completed_months, completed_years
from apps.common.money import to_money
from apps.products.catalogue import HEALTH_ADDONS, HEALTH_RULES, MOTOR_ADDONS, MOTOR_RULES
from apps.quotes.engine import (
    AddOnSpec,
    HealthRisk,
    Member,
    MotorRisk,
    RateBook,
    RatingError,
    Rule,
    price_health,
    price_motor,
)

AS_OF = date(2026, 6, 15)


def _book(rows):
    def dec(v):
        return None if v is None else D(v)

    return RateBook(tuple(Rule(f, k, dec(lo), dec(hi), D(v)) for f, k, lo, hi, v in rows))


def _addons(rows):
    return {c: AddOnSpec(c, n, str(b), D(r), m) for c, n, b, r, m in rows}


MOTOR, MOTOR_EXTRA = _book(MOTOR_RULES), _addons(MOTOR_ADDONS)
HEALTH, HEALTH_EXTRA = _book(HEALTH_RULES), _addons(HEALTH_ADDONS)


def motor(**overrides):
    values = {
        "ex_showroom_price": D("800000"),
        "engine_cc": 1197,
        "registration_date": date(2024, 6, 15),
        "city": "Pune",
        "ncb_years": 1,
        "addons": (),
    }
    values.update(overrides)
    return MotorRisk(**values)


def amounts(result):
    return {line.code: line.amount for line in result.lines}


def test_motor_premium_breakdown():
    result = price_motor(motor(addons=("ZERO_DEP", "RSA")), MOTOR, MOTOR_EXTRA, AS_OF)
    # exactly 24 months old -> 30% depreciation
    assert result.sum_insured == D("560000.00")
    assert amounts(result) == {
        "OD": D("17511.20"),  # 560000 * 3.127%  (Pune is zone A)
        "NCB": D("-3502.24"),  # 20% of OD
        "TP": D("3416.00"),
        "ZERO_DEP": D("2520.00"),
        "RSA": D("199.00"),
    }
    assert result.net_premium == D("20143.96")
    assert result.tax_amount == D("3625.91")
    assert result.total_premium == D("23769.87")


@pytest.mark.parametrize(
    ("registered", "depreciation"),
    [(date(2026, 6, 1), 5), (date(2025, 12, 15), 15), (date(2025, 6, 15), 20), (date(2018, 1, 1), 60)],
)
def test_idv_depreciation_bands(registered, depreciation):
    result = price_motor(motor(registration_date=registered, ncb_years=0), MOTOR, MOTOR_EXTRA, AS_OF)
    assert result.sum_insured == D(800000) * (100 - depreciation) / 100


@pytest.mark.parametrize(("years", "percent"), [(0, 0), (1, 20), (2, 25), (3, 35), (4, 45), (5, 50), (7, 50)])
def test_ncb_slabs(years, percent):
    result = price_motor(
        motor(registration_date=date(2018, 1, 1), ncb_years=years), MOTOR, MOTOR_EXTRA, AS_OF
    )
    assert amounts(result).get("NCB", D(0)) == -to_money(amounts(result)["OD"] * percent / 100)


def test_non_metro_city_uses_zone_b():
    result = price_motor(motor(city="Nashik"), MOTOR, MOTOR_EXTRA, AS_OF)
    assert result.factors["zone"] == "B"
    assert amounts(result)["OD"] == D("17018.40")


def test_declared_idv_within_tolerance():
    assert price_motor(motor(declared_idv=D("600000")), MOTOR, MOTOR_EXTRA, AS_OF).sum_insured == D(
        "600000.00"
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"declared_idv": D("700000")},
        {"registration_date": date(2027, 1, 1)},
        {"ncb_years": 3},  # more claim-free years than the car is old
        {"ncb_years": -1},
        {"engine_cc": 0},
        {"addons": ("UNKNOWN",)},
        {"addons": ("RSA", "RSA")},
        {"registration_date": date(2019, 1, 1), "addons": ("ZERO_DEP",)},
    ],
)
def test_motor_rejects_invalid_risk(overrides):
    with pytest.raises(RatingError):
        price_motor(motor(**overrides), MOTOR, MOTOR_EXTRA, AS_OF)


def health(members=None, **overrides):
    members = members or (Member("self", date(1992, 1, 1)), Member("spouse", date(1990, 1, 1)))
    values = {"members": members, "sum_insured": D("500000"), "city": "Mumbai", "addons": ()}
    values.update(overrides)
    return HealthRisk(**values)


def test_health_floater_discounts_all_but_eldest():
    result = price_health(health(), HEALTH, HEALTH_EXTRA, AS_OF)
    # eldest is 36 -> 8900 * 1.15; the other is 34 -> 6500 * 1.15 less 25%
    assert amounts(result) == {"MEMBER_1": D("5606.25"), "MEMBER_2": D("10235.00")}
    assert result.total_premium == result.net_premium == D("15841.25")  # GST nil


def test_health_addons_and_tier_default():
    result = price_health(
        health(city="Smalltown", addons=("CRITICAL_ILLNESS", "HOSPITAL_CASH"), sum_insured=D("1000000")),
        HEALTH,
        HEALTH_EXTRA,
        AS_OF,
    )
    assert result.factors["city_tier"] == "3"
    base = amounts(result)["MEMBER_1"] + amounts(result)["MEMBER_2"]
    assert amounts(result)["CRITICAL_ILLNESS"] == to_money(base * 12 / 100)
    assert amounts(result)["HOSPITAL_CASH"] == D("1100.00")


@pytest.mark.parametrize(
    "risk",
    [
        health(sum_insured=D("700000")),
        health(members=(Member("child", date(2020, 1, 1)),)),
        health(members=(Member("self", date(2030, 1, 1)),)),
        health(members=tuple(Member("child", date(1990, 1, 1)) for _ in range(9))),
    ],
)
def test_health_rejects_invalid_risk(risk):
    with pytest.raises(RatingError):
        price_health(risk, HEALTH, HEALTH_EXTRA, AS_OF)


def test_missing_rate_raises():
    with pytest.raises(RatingError):
        RateBook(()).get("GST")


def test_date_and_money_helpers():
    assert completed_months(date(2026, 1, 31), date(2026, 2, 28)) == 0
    assert completed_years(date(2000, 6, 16), AS_OF) == 25
    assert add_years(date(2024, 2, 29), 1) == date(2025, 2, 28)
    assert to_money("2.345") == D("2.35")
    with pytest.raises(TypeError):
        to_money(1.5)
