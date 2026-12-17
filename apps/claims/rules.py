"""Pure claim calculations."""

from decimal import Decimal

from apps.common.money import ZERO, percent_of, to_money

# Own-damage compulsory deductible by engine capacity
DEDUCTIBLE_SMALL, DEDUCTIBLE_LARGE = Decimal("1000"), Decimal("2000")
# Flat stand-in for part-wise depreciation when zero-dep cover was not bought
PARTS_DEPRECIATION_PERCENT = Decimal("20")

REQUIRED_DOCUMENTS = {
    "MOTOR": ("CLAIM_FORM", "DRIVING_LICENCE", "REPAIR_ESTIMATE"),
    "HEALTH": ("CLAIM_FORM", "DISCHARGE_SUMMARY", "HOSPITAL_BILL"),
}


def missing_documents(line: str, present: set[str]) -> list[str]:
    return [doc for doc in REQUIRED_DOCUMENTS[line] if doc not in present]


def net_of_deductions(line: str, inputs: dict, assessed: Decimal) -> Decimal:
    if line != "MOTOR":
        return to_money(assessed)
    payable = to_money(assessed)
    if "ZERO_DEP" not in inputs.get("addons", []):
        payable -= percent_of(payable, PARTS_DEPRECIATION_PERCENT)
    deductible = DEDUCTIBLE_SMALL if int(inputs["engine_cc"]) <= 1500 else DEDUCTIBLE_LARGE
    return max(payable - deductible, ZERO)


def max_payable(
    line: str, inputs: dict, assessed: Decimal, sum_insured: Decimal, committed: Decimal
) -> Decimal:
    """``committed`` is what other claims on the policy have already used up."""
    remaining = max(sum_insured - committed, ZERO)
    return to_money(min(net_of_deductions(line, inputs, assessed), remaining))
