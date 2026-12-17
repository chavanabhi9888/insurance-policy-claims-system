"""Pure renewal rules."""

from datetime import date, timedelta

REMINDER_DAYS = (30, 15, 7)
RENEWAL_WINDOW_DAYS = 44  # how early a renewal can be quoted
GRACE_DAYS = {"MOTOR": 90, "HEALTH": 30}  # motor keeps NCB for 90 days after expiry
MAX_NCB_YEARS = 5


def next_ncb_years(current: int, *, had_claim: bool, days_since_expiry: int) -> int:
    """No claim bonus: one step up after a claim-free year, lost on a claim or a long break."""
    if had_claim or days_since_expiry > GRACE_DAYS["MOTOR"]:
        return 0
    return min(current + 1, MAX_NCB_YEARS)


def reminder_bucket(days_left: int) -> int | None:
    """The tightest reminder that applies; lets a missed beat run catch up without repeats."""
    if days_left < 0:
        return None
    return next((d for d in sorted(REMINDER_DAYS) if days_left <= d), None)


def renewal_start(previous_end: date, today: date) -> date:
    return max(previous_end + timedelta(days=1), today)
