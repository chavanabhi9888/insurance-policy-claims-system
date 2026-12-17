from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.claims.services import committed_amount
from apps.commissions import services as commission_services
from apps.common.access import grant_view
from apps.common.exceptions import ConflictError, DomainError
from apps.common.money import ZERO
from apps.common.numbering import next_number
from apps.events.services import publish_event
from apps.notifications.services import notify
from apps.payments import services as payment_services
from apps.payments.handlers import FulfilmentError
from apps.payments.models import Payment, PaymentPurpose
from apps.policies.models import Policy, PolicyStatus, PolicyVersion, PremiumKind
from apps.policies.services import book_premium
from apps.policies.tasks import generate_policy_document
from apps.quotes import rating

from .calculations import ChangeError, apply_change, pro_rata
from .models import OPEN_STATUSES, Endorsement, EndorsementStatus


def _lock_policy(policy_id: int) -> Policy:
    return (
        Policy.objects.select_for_update(of=("self",))
        .select_related("product", "proposal__quote__rate_table", "customer", "agent")
        .get(pk=policy_id)
    )


@transaction.atomic
def request_endorsement(
    *, policy: Policy, actor, endorsement_type: str, changes: dict, effective_date: date
) -> Endorsement:
    policy = _lock_policy(policy.pk)
    if policy.status != PolicyStatus.ACTIVE:
        raise DomainError("Only active policies can be endorsed.", code="policy_not_active")
    if policy.endorsements.filter(status__in=OPEN_STATUSES).exists():
        raise ConflictError("Another endorsement is already in progress.", code="endorsement_open")
    version = policy.versions.get(version=policy.current_version)
    if effective_date < max(timezone.localdate(), version.effective_from) or effective_date > policy.end_date:
        raise DomainError(
            "Effective date must be today or later and within the policy period.",
            code="invalid_effective_date",
        )
    quote = policy.proposal.quote
    try:
        inputs = apply_change(policy.product.line, version.inputs, endorsement_type, changes)
    except ChangeError as exc:
        raise DomainError(str(exc), code="invalid_change") from exc
    # Same rate table and rating date as inception: only the requested change moves the price.
    result = rating.rate(policy.product, quote.rate_table, inputs, quote.rated_on)
    if result.sum_insured < committed_amount(policy.pk):
        raise DomainError("Sum insured cannot drop below claims already approved.", code="below_claimed")

    def delta(old: str, new: Decimal) -> Decimal:
        return pro_rata(Decimal(old), new, effective_date, policy.start_date, policy.end_date)

    net = delta(version.breakdown["net_premium"], result.net_premium)
    tax = delta(version.breakdown["tax_amount"], result.tax_amount)
    endorsement = Endorsement.objects.create(
        number=next_number("END"),
        policy=policy,
        base_version=version.version,
        endorsement_type=endorsement_type,
        changes=changes,
        effective_date=effective_date,
        new_inputs=inputs,
        new_breakdown=result.as_dict(),
        premium_delta_net=net,
        premium_delta_tax=tax,
        premium_delta_total=net + tax,
        requested_by=actor,
    )
    grant_view(endorsement, policy.customer, policy.agent)
    return endorsement


@transaction.atomic
def review_endorsement(*, endorsement: Endorsement, reviewer, approve: bool, note: str = "") -> Endorsement:
    _lock_policy(endorsement.policy_id)
    endorsement = Endorsement.objects.select_for_update().get(pk=endorsement.pk)
    if endorsement.status != EndorsementStatus.PENDING_APPROVAL:
        raise ConflictError("This endorsement is not awaiting approval.", code="not_pending")
    endorsement.reviewed_by, endorsement.review_note = reviewer, note
    if not approve:
        endorsement.status = EndorsementStatus.REJECTED
    elif endorsement.premium_delta_total > 0:
        endorsement.status = EndorsementStatus.PAYMENT_PENDING
    endorsement.save()
    if approve and endorsement.premium_delta_total <= 0:
        apply_endorsement(endorsement)
        endorsement.refresh_from_db()
    return endorsement


@transaction.atomic
def start_payment(*, endorsement: Endorsement) -> Payment:
    endorsement = Endorsement.objects.select_for_update().get(pk=endorsement.pk)
    if endorsement.status != EndorsementStatus.PAYMENT_PENDING:
        raise ConflictError("No payment is due on this endorsement.", code="not_payable")
    policy = endorsement.policy
    return payment_services.create_order(
        purpose=PaymentPurpose.ENDORSEMENT,
        reference_id=endorsement.pk,
        customer=policy.customer,
        agent=policy.agent,
        amount=endorsement.premium_delta_total,
    )


def fulfil_endorsement_payment(payment: Payment) -> None:
    policy_id = Endorsement.objects.values_list("policy_id", flat=True).get(pk=payment.reference_id)
    policy = _lock_policy(policy_id)
    endorsement = Endorsement.objects.select_for_update().get(pk=payment.reference_id)
    if (
        endorsement.status != EndorsementStatus.PAYMENT_PENDING
        or policy.status not in (PolicyStatus.ACTIVE, PolicyStatus.RENEWED)
        or policy.current_version != endorsement.base_version
    ):
        raise FulfilmentError("Endorsement can no longer be applied")
    apply_endorsement(endorsement)


@transaction.atomic
def apply_endorsement(endorsement: Endorsement) -> PolicyVersion:
    policy = _lock_policy(endorsement.policy_id)
    breakdown = endorsement.new_breakdown
    version = PolicyVersion.objects.create(
        policy=policy,
        version=policy.current_version + 1,
        effective_from=endorsement.effective_date,
        inputs=endorsement.new_inputs,
        breakdown=breakdown,
        sum_insured=Decimal(breakdown["sum_insured"]),
        net_premium=Decimal(breakdown["net_premium"]),
        total_premium=Decimal(breakdown["total_premium"]),
        reason=f"Endorsement {endorsement.number}",
    )
    previous = policy.versions.get(version=policy.current_version)
    policy.current_version = version.version
    policy.sum_insured = version.sum_insured
    policy.net_premium = version.net_premium
    policy.total_premium = version.total_premium
    policy.save(
        update_fields=["current_version", "sum_insured", "net_premium", "total_premium", "updated_at"]
    )
    # Commission follows the change in commissionable premium, pro-rated like the premium itself.
    commissionable = pro_rata(
        commission_services.commissionable_premium(previous.breakdown),
        commission_services.commissionable_premium(breakdown),
        endorsement.effective_date,
        policy.start_date,
        policy.end_date,
    )
    book_premium(
        policy,
        PremiumKind.ENDORSEMENT,
        endorsement.premium_delta_net,
        endorsement.premium_delta_tax,
        commissionable=commissionable,
    )
    endorsement.status, endorsement.applied_at = EndorsementStatus.APPLIED, timezone.now()
    endorsement.save()
    if endorsement.premium_delta_total < 0:
        _refund(policy, endorsement, -endorsement.premium_delta_total)
    notify(
        policy.customer,
        "endorsement_applied",
        {"number": endorsement.number, "policy": policy.number, "effective": endorsement.effective_date},
    )
    publish_event(
        "endorsement_done",
        key=policy.number,
        data={
            "endorsement": endorsement.number,
            "policy": policy.number,
            "version": version.version,
            "premium_delta": str(endorsement.premium_delta_total),
        },
    )
    transaction.on_commit(lambda: generate_policy_document.delay(version.pk))
    return version


def _refund(policy: Policy, endorsement: Endorsement, amount: Decimal) -> None:
    """Spread the return premium over captured payments for this policy, newest first."""
    payments = Payment.objects.filter(
        Q(purpose=PaymentPurpose.PROPOSAL, reference_id=policy.proposal_id)
        | Q(purpose=PaymentPurpose.ENDORSEMENT, reference_id__in=policy.endorsements.values("pk")),
        gateway_payment_id__isnull=False,
    ).order_by("-captured_at")
    remaining = amount
    for payment in payments:
        refunded = payment.refunds.aggregate(total=Sum("amount"))["total"] or ZERO
        part = min(remaining, payment.amount - refunded)
        if part > 0:
            payment_services.request_refund(
                payment=payment,
                amount=part,
                reason=f"Endorsement {endorsement.number}",
                idempotency_key=f"endorsement-{endorsement.pk}-{payment.pk}",
            )
            remaining -= part
        if remaining <= 0:
            return
    raise DomainError("Not enough captured premium to refund.", code="refund_exceeds_payment")
