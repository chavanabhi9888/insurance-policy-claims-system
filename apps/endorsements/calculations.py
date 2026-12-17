"""Pure endorsement maths."""

from datetime import date
from decimal import Decimal

from apps.common.money import to_money


class ChangeError(ValueError):
    pass


def pro_rata(old_annual: Decimal, new_annual: Decimal, effective: date, start: date, end: date) -> Decimal:
    """Signed amount for the unexpired days: positive is payable, negative is refundable."""
    if not start <= effective <= end:
        raise ChangeError("Effective date is outside the policy period.")
    term_days = (end - start).days + 1
    remaining_days = (end - effective).days + 1
    return to_money((new_annual - old_annual) * remaining_days / term_days)


def apply_change(line: str, inputs: dict, kind: str, data: dict) -> dict:
    """Return new rating inputs; never mutates the originals."""
    new = {**inputs, "addons": list(inputs.get("addons", []))}
    if kind == "ADD_ADDON":
        if data["addon"] in new["addons"]:
            raise ChangeError("This add-on is already covered.")
        new["addons"].append(data["addon"])
    elif kind == "REMOVE_ADDON":
        if data["addon"] not in new["addons"]:
            raise ChangeError("This add-on is not on the policy.")
        new["addons"].remove(data["addon"])
    elif kind == "CHANGE_CITY":
        new["city"] = data["city"]
    elif kind == "CHANGE_SUM_INSURED":
        new["declared_idv" if line == "MOTOR" else "sum_insured"] = str(data["sum_insured"])
    elif kind in ("ADD_MEMBER", "REMOVE_MEMBER"):
        if line != "HEALTH":
            raise ChangeError("Members apply to health policies only.")
        members = list(new["members"])
        if kind == "ADD_MEMBER":
            members.append(data["member"])
        else:
            index = data["member_index"]
            if not 0 <= index < len(members):
                raise ChangeError("No such member.")
            members.pop(index)
        new["members"] = members
    else:
        raise ChangeError("Unknown endorsement type.")
    return new
