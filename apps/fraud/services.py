from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q

from apps.claims.models import Claim
from apps.common.exceptions import ConflictError

from .models import FlagStatus, FraudFlag, Severity
from .rules import ClaimFacts, Thresholds, evaluate


def _original_inception(policy):
    """Renewals are continuous cover, so measure from the first policy in the chain."""
    while policy.previous_policy_id:
        policy = policy.previous_policy
    return policy.start_date


def gather_facts(claim: Claim) -> ClaimFacts:
    policy = claim.policy
    live = Claim.objects.exclude(status="REJECTED").exclude(status="CLOSED", approved_amount__isnull=True)
    same_risk = Q(policy_id=policy.pk)
    if policy.vehicle_registration:
        same_risk |= Q(policy__vehicle_registration=policy.vehicle_registration)
    year = Q(
        claimant_id=claim.claimant_id,
        incident_date__gt=claim.incident_date - timedelta(days=365),
        incident_date__lte=claim.incident_date,
    )
    counts = Claim.objects.filter(year).aggregate(
        total=Count("pk"), provider=Count("pk", filter=Q(provider_name=claim.provider_name))
    )
    return ClaimFacts(
        days_since_inception=(claim.incident_date - _original_inception(policy)).days,
        same_day_claims=live.filter(same_risk, incident_date=claim.incident_date)
        .exclude(pk=claim.pk)
        .count(),
        provider_claims=counts["provider"],
        claims_in_year=counts["total"],
    )


@transaction.atomic
def screen(claim: Claim) -> list[FraudFlag]:
    """Idempotent: a rule flags a claim once and never re-opens a reviewed flag."""
    limits = Thresholds(
        settings.FRAUD_EARLY_CLAIM_DAYS,
        settings.FRAUD_REPEAT_PROVIDER_CLAIMS,
        settings.FRAUD_FREQUENT_CLAIMS_PER_YEAR,
    )
    return [
        FraudFlag.objects.get_or_create(
            claim=claim, rule_code=hit.code, defaults={"severity": hit.severity, "detail": hit.detail}
        )[0]
        for hit in evaluate(gather_facts(claim), limits)
    ]


def blocking_flags(claim: Claim) -> list[str]:
    return list(
        claim.fraud_flags.filter(severity=Severity.HIGH)
        .exclude(status=FlagStatus.CLEARED)
        .values_list("rule_code", flat=True)
    )


@transaction.atomic
def review_flag(*, flag: FraudFlag, reviewer, status: str, note: str) -> FraudFlag:
    flag = FraudFlag.objects.select_for_update().get(pk=flag.pk)
    if flag.status != FlagStatus.OPEN:
        raise ConflictError("This flag has already been reviewed.", code="already_reviewed")
    flag.status, flag.reviewed_by, flag.review_note = status, reviewer, note
    flag.save(update_fields=["status", "reviewed_by", "review_note", "updated_at"])
    return flag
