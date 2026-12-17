"""Pure referral rules: which proposals need a human underwriter."""

from decimal import Decimal

MAX_AUTO_VEHICLE_AGE = 10
MAX_AUTO_MEMBER_AGE = 60
MAX_AUTO_HEALTH_SUM_INSURED = Decimal("1000000")


def referral_reason(line: str, factors: dict, sum_insured: Decimal) -> str:
    if line == "MOTOR" and factors.get("vehicle_age_years", 0) > MAX_AUTO_VEHICLE_AGE:
        return f"Vehicle older than {MAX_AUTO_VEHICLE_AGE} years"
    if line == "HEALTH":
        if factors.get("eldest_age", 0) > MAX_AUTO_MEMBER_AGE:
            return f"Member older than {MAX_AUTO_MEMBER_AGE}"
        if sum_insured > MAX_AUTO_HEALTH_SUM_INSURED:
            return "High sum insured"
    return ""
