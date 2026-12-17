"""Claim workflow. Every state change goes through here, under row locks.

Lock order is always policy first, then claim, so concurrent operations cannot deadlock.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django_fsm import TransitionNotAllowed

from apps.accounts.models import Role, User
from apps.common.access import grant_view, revoke_view
from apps.common.exceptions import ConflictError, DomainError, ForbiddenError
from apps.common.money import ZERO, to_money
from apps.common.numbering import next_number
from apps.events.services import publish_event
from apps.fraud import services as fraud
from apps.fraud.tasks import screen_claim
from apps.notifications.services import notify
from apps.policies.models import Policy, PolicyStatus

from . import rules
from .models import Claim, ClaimDocument, ClaimEvent, ClaimStatus, SurveyReport
from .validators import validate_upload

OPEN_FOR_UPLOAD = (
    ClaimStatus.FNOL,
    ClaimStatus.DOCUMENTS_PENDING,
    ClaimStatus.SURVEY,
    ClaimStatus.ASSESSMENT,
)


def _lock(claim: Claim) -> Claim:
    return (
        Claim.objects.select_for_update(of=("self",))
        .select_related("policy__product", "policy_version", "claimant")
        .get(pk=claim.pk)
    )


def _apply(claim: Claim, actor: User, note: str, transition_name: str, *args) -> Claim:
    """Run an FSM transition, restart the SLA clock, record the timeline and tell the claimant."""
    previous = claim.status
    try:
        getattr(claim, transition_name)(*args)
    except TransitionNotAllowed as exc:
        raise ConflictError(
            f"Cannot {transition_name.replace('_', ' ')} a claim in status {previous}.",
            code="invalid_transition",
        ) from exc
    hours = settings.CLAIM_SLA_HOURS.get(claim.status)
    claim.sla_due_at = timezone.now() + timedelta(hours=hours) if hours else None
    claim.sla_breached_at = None
    claim.save()
    ClaimEvent.objects.create(
        claim=claim, from_status=previous, to_status=claim.status, actor=actor, note=note[:255]
    )
    notify(claim.claimant, "claim_status", {"number": claim.number, "status": claim.get_status_display()})
    return claim


@transaction.atomic
def register_claim(
    *,
    policy: Policy,
    actor: User,
    incident_date: date,
    description: str,
    provider_name: str,
    claimed_amount: Decimal,
) -> Claim:
    if actor.role not in (Role.CUSTOMER, Role.AGENT, Role.CLAIMS_OFFICER, Role.ADMIN):
        raise ForbiddenError("Your role cannot register claims.")
    policy = (
        Policy.objects.select_for_update(of=("self",)).select_related("customer", "agent").get(pk=policy.pk)
    )
    if policy.status == PolicyStatus.CANCELLED:
        raise DomainError("This policy is cancelled.", code="policy_cancelled")
    if not policy.start_date <= incident_date <= min(policy.end_date, timezone.localdate()):
        raise DomainError("The incident date is outside the period of cover.", code="not_covered")
    version = policy.versions.filter(effective_from__lte=incident_date).order_by("-version").first()
    now = timezone.now()
    claim = Claim.objects.create(
        number=next_number("CLM"),
        policy=policy,
        policy_version=version,
        claimant=policy.customer,
        incident_date=incident_date,
        description=description,
        provider_name=" ".join(provider_name.split()).title(),
        claimed_amount=to_money(claimed_amount),
        reported_at=now,
        sla_due_at=now + timedelta(hours=settings.CLAIM_SLA_HOURS["FNOL"]),
    )
    ClaimEvent.objects.create(claim=claim, to_status=claim.status, actor=actor, note="Claim registered")
    grant_view(claim, policy.customer, policy.agent)
    publish_event(
        "claim_registered",
        key=claim.number,
        data={
            "claim": claim.number,
            "policy": policy.number,
            "claimed_amount": str(claim.claimed_amount),
            "incident_date": str(claim.incident_date),
        },
    )
    transaction.on_commit(lambda: screen_claim.delay(claim.pk))
    notify(policy.customer, "claim_status", {"number": claim.number, "status": claim.get_status_display()})
    return claim


@transaction.atomic
def request_documents(*, claim: Claim, actor: User, note: str = "") -> Claim:
    return _apply(_lock(claim), actor, note, "request_documents")


@transaction.atomic
def add_document(*, claim: Claim, actor: User, doc_type: str, upload) -> ClaimDocument:
    claim = _lock(claim)
    if claim.status not in OPEN_FOR_UPLOAD:
        raise ConflictError("Documents can no longer be added to this claim.", code="claim_not_open")
    validate_upload(upload)
    return ClaimDocument.objects.create(
        claim=claim,
        doc_type=doc_type,
        file=upload,
        original_name=upload.name[-150:],
        size=upload.size,
        uploaded_by=actor,
    )


@transaction.atomic
def verify_document(*, document: ClaimDocument, actor: User) -> ClaimDocument:
    document = ClaimDocument.objects.select_for_update().get(pk=document.pk)
    document.verified_by = actor
    document.save(update_fields=["verified_by", "updated_at"])
    return document


@transaction.atomic
def assign_surveyor(*, claim: Claim, actor: User, surveyor: User) -> Claim:
    """First assignment moves the claim to survey; later calls reassign."""
    if surveyor.role != Role.SURVEYOR or not surveyor.is_active:
        raise DomainError("The assignee must be an active surveyor.", code="not_a_surveyor")
    claim = _lock(claim)
    if claim.status == ClaimStatus.SURVEY:
        revoke_view(claim, claim.surveyor)
        claim.surveyor = surveyor
        claim.save(update_fields=["surveyor", "updated_at"])
        ClaimEvent.objects.create(
            claim=claim,
            from_status=claim.status,
            to_status=claim.status,
            actor=actor,
            note="Surveyor reassigned",
        )
    else:
        present = set(claim.documents.values_list("doc_type", flat=True))
        missing = rules.missing_documents(claim.policy.product.line, present)
        if claim.status == ClaimStatus.DOCUMENTS_PENDING and missing:
            raise DomainError(
                "Mandatory documents are missing.", code="documents_missing", details={"missing": missing}
            )
        claim = _apply(claim, actor, "Surveyor assigned", "start_survey", surveyor)
    grant_view(claim, surveyor)
    return claim


@transaction.atomic
def submit_survey(*, claim: Claim, actor: User, findings: str, estimated_loss: Decimal) -> Claim:
    claim = _lock(claim)
    if claim.surveyor_id != actor.pk:
        raise ForbiddenError("Only the assigned surveyor can submit this survey.")
    claim = _apply(claim, actor, "Survey submitted", "complete_survey", to_money(estimated_loss))
    SurveyReport.objects.create(
        claim=claim, surveyor=actor, findings=findings, estimated_loss=claim.assessed_amount
    )
    return claim


def committed_amount(policy_id: int, exclude_claim_id: int | None = None) -> Decimal:
    queryset = Claim.objects.filter(policy_id=policy_id, approved_amount__isnull=False)
    if exclude_claim_id:
        queryset = queryset.exclude(pk=exclude_claim_id)
    return queryset.aggregate(total=Sum("approved_amount"))["total"] or ZERO


def payable_limit(claim: Claim) -> Decimal:
    version = claim.policy_version
    return rules.max_payable(
        claim.policy.product.line,
        version.inputs,
        claim.assessed_amount or ZERO,
        version.sum_insured,
        committed_amount(claim.policy_id, claim.pk),
    )


@transaction.atomic
def approve_claim(*, claim: Claim, actor: User, amount: Decimal | None = None, note: str = "") -> Claim:
    # Locking the policy serialises approvals of *different* claims that share one sum insured.
    Policy.objects.select_for_update().get(pk=claim.policy_id)
    claim = _lock(claim)
    if claim.status != ClaimStatus.ASSESSMENT:
        raise ConflictError(f"Cannot approve a claim in status {claim.status}.", code="invalid_transition")

    line = claim.policy.product.line
    verified = set(claim.documents.filter(verified_by__isnull=False).values_list("doc_type", flat=True))
    unverified = rules.missing_documents(line, verified)
    if unverified:
        raise DomainError(
            "Mandatory documents are not verified.",
            code="documents_unverified",
            details={"missing": unverified},
        )

    # Screen again inside the lock so an approval can never outrun the background task.
    fraud.screen(claim)
    held = fraud.blocking_flags(claim)
    if held:
        raise ConflictError(
            "Open high-severity fraud flags must be cleared first.",
            code="fraud_hold",
            details={"rules": held},
        )

    limit = payable_limit(claim)
    amount = limit if amount is None else to_money(amount)
    if amount <= 0:
        raise DomainError("Nothing is payable on this claim; reject it instead.", code="nothing_payable")
    if amount > limit:
        raise DomainError(
            "Amount exceeds what is payable.", code="exceeds_payable", details={"max_payable": str(limit)}
        )
    if amount > settings.CLAIM_OFFICER_AUTHORITY_LIMIT and actor.role == Role.CLAIMS_OFFICER:
        raise ForbiddenError(
            "Above your authority limit; an underwriter or admin must approve.", code="authority_limit"
        )
    return _apply(claim, actor, note or f"Approved {amount}", "approve", amount, actor, timezone.now())


@transaction.atomic
def reject_claim(*, claim: Claim, actor: User, reason: str) -> Claim:
    return _apply(_lock(claim), actor, reason, "reject", reason, actor, timezone.now())


@transaction.atomic
def settle_claim(*, claim: Claim, actor: User, payout_reference: str) -> Claim:
    claim = _lock(claim)
    if Claim.objects.filter(payout_reference=payout_reference).exists():
        raise ConflictError("This payout reference is already used.", code="duplicate_payout_reference")
    claim = _apply(claim, actor, f"Paid: {payout_reference}", "settle", payout_reference, timezone.now())
    publish_event(
        "claim_settled",
        key=claim.number,
        data={"claim": claim.number, "policy": claim.policy.number, "amount": str(claim.settled_amount)},
    )
    return claim


@transaction.atomic
def close_claim(*, claim: Claim, actor: User, note: str = "") -> Claim:
    return _apply(_lock(claim), actor, note, "close", timezone.now())


@transaction.atomic
def withdraw_claim(*, claim: Claim, actor: User, note: str = "") -> Claim:
    claim = _lock(claim)
    if actor.pk != claim.claimant_id:
        raise ForbiddenError("Only the claimant can withdraw a claim.")
    return _apply(claim, actor, note or "Withdrawn by claimant", "withdraw", timezone.now())
