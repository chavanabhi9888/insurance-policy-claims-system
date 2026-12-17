from datetime import date

from django.utils import timezone

from apps.claims.models import Claim
from apps.common.exceptions import DomainError

from . import rules


def had_claim(policy) -> bool:
    """Any claim that was paid or is still live counts; rejected and withdrawn ones do not."""
    claims = Claim.objects.filter(policy=policy)
    paid = claims.filter(approved_amount__isnull=False).exists()
    live = claims.filter(status__in=["FNOL", "DOCUMENTS_PENDING", "SURVEY", "ASSESSMENT"]).exists()
    return paid or live


def eligible_ncb(policy) -> int:
    version = policy.versions.order_by("-version").first()
    return rules.next_ncb_years(
        int(version.inputs.get("ncb_years", 0)),
        had_claim=had_claim(policy),
        days_since_expiry=(timezone.localdate() - policy.end_date).days,
    )


def check_renewal_quote(quote, start_date: date) -> None:
    """A claim or a break since the quote was priced can invalidate it."""
    previous = quote.previous_policy
    expected = rules.renewal_start(previous.end_date, timezone.localdate())
    if start_date != expected:
        raise DomainError(f"A renewal must start on {expected}.", code="invalid_start_date")
    if previous.product.line == "MOTOR" and int(quote.inputs.get("ncb_years", 0)) > eligible_ncb(previous):
        raise DomainError("No claim bonus has changed; request a new renewal quote.", code="requote_required")
