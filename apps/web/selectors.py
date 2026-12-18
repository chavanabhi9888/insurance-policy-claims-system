"""Figures for the leadership dashboard, built on the report selectors."""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.claims.models import UNDECIDED, Claim
from apps.common.money import ZERO
from apps.fraud.models import FraudFlag
from apps.policies.models import Policy, PolicyStatus
from apps.reports import selectors as reports


def _loss_verdict(percent: Decimal | None) -> tuple[str, str]:
    if percent is None:
        return "wait", "Not enough premium earned yet to judge."
    if percent <= 70:
        return "good", "Healthy: claims are well within premium earned."
    if percent <= 100:
        return "wait", "Watch closely: claims are eating most of the premium."
    return "bad", "Loss making: claims exceed the premium earned. Review pricing and claims."


def executive_summary() -> dict:
    today = timezone.localdate()
    start = today - timedelta(days=365)
    gwp = reports.gwp(start, today)
    loss = reports.loss_ratio(start, today)["rows"]
    earned = sum((r["earned_premium"] for r in loss), ZERO)
    incurred = sum((r["incurred_claims"] for r in loss), ZERO)
    ratio = (incurred * 100 / earned).quantize(Decimal("0.1")) if earned else None

    by_line: dict[str, Decimal] = {}
    for row in gwp["rows"]:
        by_line[row["line"]] = by_line.get(row["line"], ZERO) + row["amount"]
    biggest = max(by_line.values(), default=ZERO)

    claims = Claim.objects.aggregate(
        open=Count("pk", filter=Q(status__in=UNDECIDED)),
        awaiting_payment=Count("pk", filter=Q(status="APPROVED")),
        overdue=Count("pk", filter=Q(sla_breached_at__isnull=False) & Q(status__in=UNDECIDED)),
    )
    tone, advice = _loss_verdict(ratio)
    return {
        "gwp_total": gwp["total"],
        "lines": [
            {"line": line, "amount": amount, "width": int(amount * 100 / biggest) if biggest else 0}
            for line, amount in sorted(by_line.items())
        ],
        "loss_ratio": ratio,
        "loss_tone": tone,
        "loss_advice": advice,
        "loss_rows": loss,
        "active_policies": Policy.objects.filter(status=PolicyStatus.ACTIVE).count(),
        "claims": claims,
        "open_flags": FraudFlag.objects.filter(status="OPEN").count(),
        "renewals_due": Policy.objects.filter(
            status=PolicyStatus.ACTIVE, end_date__range=(today, today + timedelta(days=30))
        ).count(),
        "top_agents": Policy.objects.filter(agent__isnull=False)
        .values("agent__full_name")
        .annotate(policies=Count("pk"), premium=Sum("net_premium"))
        .order_by("-premium")[:5],
    }


def cached_executive_summary() -> dict:
    """The dashboard figures, recomputed at most once per EXECUTIVE_SUMMARY_TTL seconds."""
    ttl = settings.EXECUTIVE_SUMMARY_TTL
    if not ttl:
        return executive_summary()
    return cache.get_or_set("web:executive-summary", executive_summary, ttl)
