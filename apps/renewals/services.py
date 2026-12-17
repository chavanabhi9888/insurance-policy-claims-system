from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.common.dates import completed_years
from apps.common.exceptions import ConflictError, DomainError
from apps.notifications.services import notify
from apps.policies.models import Policy, PolicyStatus
from apps.quotes.models import Quote, QuoteStatus
from apps.quotes.services import create_quote

from . import eligibility, rules
from .models import RenewalNotice


def _renewal_inputs(policy: Policy, start) -> dict:
    version = policy.versions.order_by("-version").first()
    inputs = {**version.inputs}
    if policy.product.line != "MOTOR":
        return inputs
    inputs.pop("declared_idv", None)  # IDV is recalculated for the older vehicle
    age = completed_years(start.fromisoformat(inputs["registration_date"]), start)
    inputs["ncb_years"] = min(eligibility.eligible_ncb(policy), age)
    limits = {a.code: a.max_vehicle_age for a in policy.product.addons.filter(is_active=True)}
    inputs["addons"] = [
        code
        for code in inputs.get("addons", [])
        if code in limits and (limits[code] is None or age <= limits[code])
    ]
    return inputs


@transaction.atomic
def create_renewal_quote(*, policy: Policy) -> Quote:
    policy = (
        Policy.objects.select_for_update(of=("self",))
        .select_related("product", "customer", "agent")
        .get(pk=policy.pk)
    )
    today = timezone.localdate()
    if policy.status not in (PolicyStatus.ACTIVE, PolicyStatus.EXPIRED):
        raise ConflictError("This policy cannot be renewed.", code="not_renewable")
    if policy.end_date > today + timedelta(days=rules.RENEWAL_WINDOW_DAYS):
        raise DomainError(f"Renewal opens {rules.RENEWAL_WINDOW_DAYS} days before expiry.", code="too_early")
    if (today - policy.end_date).days > rules.GRACE_DAYS[policy.product.line]:
        raise DomainError("The renewal grace period has passed; buy a new policy.", code="lapsed")
    if policy.renewal_quotes.filter(
        status=QuoteStatus.CONVERTED, proposal__status__in=["PAYMENT_PENDING", "UNDERWRITING_REVIEW"]
    ).exists():
        raise ConflictError("A renewal proposal is already in progress.", code="renewal_in_progress")
    start = rules.renewal_start(policy.end_date, today)
    return create_quote(
        product=policy.product,
        customer=policy.customer,
        agent=policy.agent,
        inputs=_renewal_inputs(policy, start),
        as_of=start,
        previous_policy=policy,
    )


def send_reminders() -> int:
    today = timezone.localdate()
    due = Policy.objects.filter(
        status=PolicyStatus.ACTIVE, end_date__range=(today, today + timedelta(days=max(rules.REMINDER_DAYS)))
    ).select_related("customer")
    sent = 0
    for policy in due.iterator(chunk_size=500):
        bucket = rules.reminder_bucket((policy.end_date - today).days)
        with transaction.atomic():
            _, created = RenewalNotice.objects.get_or_create(policy=policy, days_before=bucket)
            if created:
                notify(
                    policy.customer,
                    "renewal_reminder",
                    {"number": policy.number, "days": (policy.end_date - today).days, "end": policy.end_date},
                    channels=("EMAIL", "SMS", "WHATSAPP"),
                )
                sent += 1
    return sent


def process_expiries() -> dict:
    """ACTIVE past its end date becomes EXPIRED; EXPIRED past grace becomes LAPSED."""
    today = timezone.localdate()
    with transaction.atomic():
        expired = 0
        for policy in Policy.objects.select_for_update().filter(
            status=PolicyStatus.ACTIVE, end_date__lt=today
        ):
            policy.status = PolicyStatus.EXPIRED
            policy.save(update_fields=["status", "updated_at"])
            expired += 1
    lapsed = 0
    for line, grace in rules.GRACE_DAYS.items():
        with transaction.atomic():
            stale = (
                Policy.objects.select_for_update(of=("self",))
                .select_related("customer")
                .filter(
                    status=PolicyStatus.EXPIRED,
                    product__line=line,
                    end_date__lt=today - timedelta(days=grace),
                )
            )
            for policy in stale:
                policy.status = PolicyStatus.LAPSED
                policy.save(update_fields=["status", "updated_at"])
                notify(policy.customer, "policy_lapsed", {"number": policy.number})
                lapsed += 1
    return {"expired": expired, "lapsed": lapsed}
