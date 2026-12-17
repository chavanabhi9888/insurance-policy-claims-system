from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Sum

from apps.common.dates import add_years
from apps.common.exceptions import ConflictError
from apps.common.money import ZERO, percent_of
from apps.notifications.services import notify

from .models import BusinessType, CommissionEntry, CommissionRule, PayoutStatement, StatementStatus


def commissionable_premium(breakdown: dict) -> Decimal:
    """Net premium excluding the statutory third-party portion, which pays no commission here."""
    third_party = sum((Decimal(x["amount"]) for x in breakdown["lines"] if x["code"] == "TP"), ZERO)
    return Decimal(breakdown["net_premium"]) - third_party


def accrue(ledger, commissionable: Decimal) -> CommissionEntry | None:
    policy = ledger.policy
    if policy.agent_id is None or commissionable == 0:
        return None
    business = BusinessType.RENEWAL if policy.previous_policy_id else BusinessType.NEW
    rule = (
        CommissionRule.objects.filter(
            product_id=policy.product_id, business_type=business, effective_from__lte=ledger.written_on
        )
        .order_by("-effective_from")
        .first()
    )
    if rule is None:
        return None
    return CommissionEntry.objects.create(
        agent_id=policy.agent_id,
        policy=policy,
        ledger=ledger,
        base_amount=commissionable,
        rate_percent=rule.rate_percent,
        amount=percent_of(commissionable, rule.rate_percent),
        earned_on=ledger.written_on,
    )


def month_bounds(period: date) -> tuple[date, date]:
    start = period.replace(day=1)
    if start.month == 12:
        return start, add_years(start, 1).replace(month=1)
    return start, start.replace(month=start.month + 1)


def generate_statements(period: date) -> list[PayoutStatement]:
    """One statement per agent per month. Unpaid negatives carry forward until covered."""
    start, end = month_bounds(period)
    pending = CommissionEntry.objects.filter(statement__isnull=True, earned_on__lt=end)
    created = []
    for agent_id in pending.values_list("agent_id", flat=True).order_by().distinct():
        with transaction.atomic():
            if PayoutStatement.objects.filter(agent_id=agent_id, period=start).exists():
                continue
            entries = pending.filter(agent_id=agent_id)
            ids = list(entries.select_for_update().values_list("pk", flat=True))
            gross = CommissionEntry.objects.filter(pk__in=ids).aggregate(t=Sum("amount"))["t"] or ZERO
            if gross <= 0:
                continue
            tds = percent_of(gross, Decimal(settings.COMMISSION_TDS_PERCENT))
            statement = PayoutStatement.objects.create(
                agent_id=agent_id, period=start, gross_amount=gross, tds_amount=tds, net_amount=gross - tds
            )
            CommissionEntry.objects.filter(pk__in=ids).update(statement=statement)
            created.append(statement)
    return created


@transaction.atomic
def mark_paid(*, statement: PayoutStatement, reference: str) -> PayoutStatement:
    statement = PayoutStatement.objects.select_for_update().select_related("agent").get(pk=statement.pk)
    if statement.status == StatementStatus.PAID:
        raise ConflictError("Statement is already paid.", code="already_paid")
    statement.status, statement.payment_reference = StatementStatus.PAID, reference
    statement.save(update_fields=["status", "payment_reference", "updated_at"])
    notify(
        statement.agent,
        "commission_paid",
        {"amount": statement.net_amount, "period": f"{statement.period:%B %Y}"},
    )
    return statement
