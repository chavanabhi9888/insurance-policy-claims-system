from datetime import date
from decimal import Decimal

from apps.common.dates import completed_months
from apps.common.money import HUNDRED, percent_of, to_money

from .common import addon_amount, build_result, select_addons
from .types import AddOnSpec, MotorRisk, PremiumLine, PremiumResult, RateBook, RatingError


def compute_idv(risk: MotorRisk, book: RateBook, as_of: date) -> Decimal:
    """Insured Declared Value: ex-showroom price less age depreciation.

    The customer may declare a different IDV within the configured tolerance.
    """
    age_months = completed_months(risk.registration_date, as_of)
    depreciation = book.get("DEPRECIATION", at=age_months)
    idv = to_money(risk.ex_showroom_price * (HUNDRED - depreciation) / HUNDRED)
    if risk.declared_idv is None:
        return idv
    tolerance = percent_of(idv, book.get("IDV_TOLERANCE"))
    if not idv - tolerance <= risk.declared_idv <= idv + tolerance:
        raise RatingError(f"Declared IDV must be between {idv - tolerance} and {idv + tolerance}.")
    return to_money(risk.declared_idv)


def price_motor(risk: MotorRisk, book: RateBook, addons: dict[str, AddOnSpec], as_of: date) -> PremiumResult:
    if risk.registration_date > as_of:
        raise RatingError("Registration date cannot be in the future.")
    if risk.ex_showroom_price <= 0 or risk.engine_cc <= 0:
        raise RatingError("Vehicle price and engine capacity must be positive.")
    if risk.ncb_years < 0:
        raise RatingError("NCB years cannot be negative.")

    age_years = completed_months(risk.registration_date, as_of) // 12
    if risk.ncb_years > age_years:
        raise RatingError("Claim-free years cannot exceed the age of the vehicle.")

    city = risk.city.strip().lower()
    zone = "A" if book.find("ZONE_A_CITY", key=city) is not None else "B"
    idv = compute_idv(risk, book, as_of)

    own_damage = percent_of(idv, book.get("OD_RATE", key=zone, at=age_years))
    ncb_percent = book.get("NCB", at=risk.ncb_years)
    lines = [PremiumLine("OD", "Own damage premium", own_damage)]
    if ncb_percent:
        lines.append(
            PremiumLine(
                "NCB", f"No claim bonus ({ncb_percent.normalize():f}%)", -percent_of(own_damage, ncb_percent)
            )
        )
    lines.append(
        PremiumLine("TP", "Third party liability", to_money(book.get("TP_PREMIUM", at=risk.engine_cc)))
    )

    for spec in select_addons(risk.addons, addons):
        if spec.max_vehicle_age is not None and age_years > spec.max_vehicle_age:
            raise RatingError(
                f"{spec.name} is not available for vehicles older than {spec.max_vehicle_age} years."
            )
        lines.append(PremiumLine(spec.code, spec.name, addon_amount(spec, sum_insured=idv, base=own_damage)))

    return build_result(
        idv,
        lines,
        book.get("GST"),
        {"zone": zone, "vehicle_age_years": age_years, "ncb_percent": str(ncb_percent)},
    )
