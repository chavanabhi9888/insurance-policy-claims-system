"""Read-only aggregates. Each report runs a fixed number of queries, whatever the data volume."""

from datetime import date
from decimal import Decimal

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from apps.claims.models import UNDECIDED, Claim
from apps.common.money import ZERO, to_money
from apps.policies.models import Policy, PolicyStatus, PremiumLedger


def gwp(start: date, end: date) -> dict:
    """Gross written premium, net of GST, by month, product line and kind of business."""
    rows = list(
        PremiumLedger.objects.filter(written_on__range=(start, end))
        .values(line=F("policy__product__line"), month=TruncMonth("written_on"), business=F("kind"))
        .annotate(amount=Sum("net_amount"))
        .order_by("month", "line", "business")
    )
    return {"total": sum((r["amount"] for r in rows), ZERO), "rows": rows}


def _ratio(numerator, denominator) -> Decimal | None:
    return to_money(Decimal(numerator) * 100 / Decimal(denominator)) if denominator else None


def loss_ratio(start: date, end: date) -> dict:
    """Incurred claims over earned premium for losses and exposure inside the window.

    Incurred = approved amounts plus the reserve (assessed, else claimed) on open claims.
    Earned = written premium spread evenly over the policy term.
    """
    end = min(end, timezone.localdate())
    earned: dict[str, Decimal] = {}
    policies = (
        Policy.objects.filter(start_date__lte=end, end_date__gte=start)
        .exclude(status=PolicyStatus.CANCELLED)
        .annotate(written=Sum("ledger__net_amount"))
        .values_list("product__line", "start_date", "end_date", "written")
    )
    for line, first, last, written in policies.iterator(chunk_size=2000):
        days = (min(last, end) - max(first, start)).days + 1
        if days > 0 and written:
            earned[line] = earned.get(line, ZERO) + written * days / ((last - first).days + 1)

    claims = (
        Claim.objects.filter(incident_date__range=(start, end))
        .values(line=F("policy__product__line"))
        .annotate(
            paid=Sum("approved_amount"),
            assessed=Sum("assessed_amount", filter=Q(status__in=UNDECIDED)),
            claimed=Sum("claimed_amount", filter=Q(status__in=UNDECIDED, assessed_amount__isnull=True)),
        )
        .order_by()
    )
    incurred = {
        r["line"]: (r["paid"] or ZERO) + (r["assessed"] or ZERO) + (r["claimed"] or ZERO) for r in claims
    }
    rows = [
        {
            "line": line,
            "earned_premium": to_money(earned.get(line, ZERO)),
            "incurred_claims": incurred.get(line, ZERO),
            "loss_ratio_percent": _ratio(incurred.get(line, ZERO), earned.get(line, ZERO)),
        }
        for line in sorted(set(earned) | set(incurred))
    ]
    return {"rows": rows}


def _hours(value) -> float | None:
    return round(value.total_seconds() / 3600, 2) if value is not None else None


def claims_tat(start: date, end: date) -> dict:
    """Turnaround time for claims reported in the window."""

    def since_report(column):
        return ExpressionWrapper(F(column) - F("reported_at"), output_field=DurationField())

    rows = (
        Claim.objects.filter(reported_at__date__range=(start, end))
        .values(line=F("policy__product__line"))
        .annotate(
            claims=Count("pk"),
            decision=Avg(since_report("decided_at")),
            settlement=Avg(since_report("settled_at")),
            open_breaches=Count("pk", filter=Q(sla_breached_at__isnull=False)),
        )
        .order_by("line")
    )
    return {
        "rows": [
            {
                "line": r["line"],
                "claims": r["claims"],
                "avg_hours_to_decision": _hours(r["decision"]),
                "avg_hours_to_settlement": _hours(r["settlement"]),
                "open_sla_breaches": r["open_breaches"],
            }
            for r in rows
        ]
    }


def renewal_ratio(start: date, end: date) -> dict:
    """Of the policies that expired in the window, how many were renewed."""
    end = min(end, timezone.localdate())
    rows = (
        Policy.objects.filter(end_date__range=(start, end))
        .exclude(status=PolicyStatus.CANCELLED)
        .values(line=F("product__line"))
        .annotate(due=Count("pk"), renewed=Count("renewal"))
        .order_by("line")
    )
    return {"rows": [{**r, "renewal_ratio_percent": _ratio(r["renewed"], r["due"])} for r in rows]}


def dashboard(start: date, end: date) -> dict:
    return {
        "from": start,
        "to": end,
        "gwp": gwp(start, end),
        "loss_ratio": loss_ratio(start, end),
        "claims_tat": claims_tat(start, end),
        "renewal_ratio": renewal_ratio(start, end),
    }
