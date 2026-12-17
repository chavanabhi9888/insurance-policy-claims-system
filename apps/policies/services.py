from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import KYCStatus
from apps.commissions import services as commission_services
from apps.common.access import grant_view
from apps.common.dates import add_years
from apps.common.exceptions import ConflictError, DomainError
from apps.common.money import to_money
from apps.common.numbering import next_number
from apps.events.services import publish_event
from apps.payments import services as payment_services
from apps.payments.handlers import FulfilmentError
from apps.payments.models import Payment, PaymentPurpose
from apps.products.models import ProductLine
from apps.quotes.models import Quote, QuoteStatus
from apps.renewals import eligibility

from .models import Policy, PolicyStatus, PolicyVersion, PremiumKind, PremiumLedger, Proposal, ProposalStatus
from .underwriting import referral_reason

MAX_ADVANCE_DAYS = 45


def normalise_registration(value: str) -> str:
    return value.replace(" ", "").replace("-", "").upper()


def has_overlapping_cover(registration: str, start: date) -> bool:
    return Policy.objects.filter(
        vehicle_registration=registration,
        status__in=[PolicyStatus.ACTIVE, PolicyStatus.RENEWED],
        end_date__gte=start,
    ).exists()


@transaction.atomic
def create_proposal(*, quote: Quote, start_date: date, nominee_name: str, nominee_relation: str) -> Proposal:
    quote = (
        Quote.objects.select_for_update(of=("self",))
        .select_related("product", "customer", "agent")
        .get(pk=quote.pk)
    )
    today = timezone.localdate()
    if quote.status != QuoteStatus.OPEN:
        raise ConflictError("This quote has already been used.", code="quote_used")
    if quote.is_expired:
        raise DomainError("This quote has expired; request a new one.", code="quote_expired")
    if quote.customer.kyc_status != KYCStatus.VERIFIED:
        raise DomainError("Customer KYC must be verified first.", code="kyc_required")
    if not today <= start_date <= today + timedelta(days=MAX_ADVANCE_DAYS):
        raise DomainError(
            f"Start date must be between today and {MAX_ADVANCE_DAYS} days ahead.", code="invalid_start_date"
        )
    if quote.previous_policy_id:
        eligibility.check_renewal_quote(quote, start_date)
    if quote.product.line == ProductLine.MOTOR:
        registration = normalise_registration(quote.inputs["registration_number"])
        if has_overlapping_cover(registration, start_date):
            raise ConflictError("This vehicle already has cover for that period.", code="overlapping_cover")

    reason = referral_reason(quote.product.line, quote.breakdown["factors"], quote.sum_insured)
    proposal = Proposal.objects.create(
        quote=quote,
        customer=quote.customer,
        agent=quote.agent,
        start_date=start_date,
        nominee_name=nominee_name,
        nominee_relation=nominee_relation,
        status=ProposalStatus.UNDERWRITING_REVIEW if reason else ProposalStatus.PAYMENT_PENDING,
        referral_reason=reason,
    )
    quote.status = QuoteStatus.CONVERTED
    quote.save(update_fields=["status", "updated_at"])
    grant_view(proposal, proposal.customer, proposal.agent)
    return proposal


@transaction.atomic
def review_proposal(*, proposal: Proposal, reviewer, approve: bool, note: str = "") -> Proposal:
    proposal = Proposal.objects.select_for_update().get(pk=proposal.pk)
    if proposal.status != ProposalStatus.UNDERWRITING_REVIEW:
        raise ConflictError("This proposal is not awaiting review.", code="not_in_review")
    proposal.status = ProposalStatus.PAYMENT_PENDING if approve else ProposalStatus.REJECTED
    proposal.reviewed_by, proposal.review_note = reviewer, note
    proposal.save(update_fields=["status", "reviewed_by", "review_note", "updated_at"])
    return proposal


@transaction.atomic
def start_payment(*, proposal: Proposal) -> Payment:
    proposal = (
        Proposal.objects.select_for_update(of=("self",))
        .select_related("quote", "customer", "agent")
        .get(pk=proposal.pk)
    )
    if proposal.status != ProposalStatus.PAYMENT_PENDING:
        raise ConflictError("This proposal is not awaiting payment.", code="not_payable")
    return payment_services.create_order(
        purpose=PaymentPurpose.PROPOSAL,
        reference_id=proposal.pk,
        customer=proposal.customer,
        agent=proposal.agent,
        amount=proposal.quote.total_premium,
    )


def fulfil_proposal_payment(payment: Payment) -> None:
    proposal = Proposal.objects.select_for_update().get(pk=payment.reference_id)
    if proposal.status != ProposalStatus.PAYMENT_PENDING:
        raise FulfilmentError("Proposal is no longer awaiting payment")
    issue_policy(proposal)


@transaction.atomic
def issue_policy(proposal: Proposal) -> Policy:
    from .tasks import generate_policy_document

    quote = Quote.objects.select_related("product").get(pk=proposal.quote_id)
    previous = None
    if quote.previous_policy_id:
        previous = Policy.objects.select_for_update().get(pk=quote.previous_policy_id)
        if previous.status not in (PolicyStatus.ACTIVE, PolicyStatus.EXPIRED):
            raise FulfilmentError("The expiring policy can no longer be renewed")
    today = timezone.localdate()
    start = max(proposal.start_date, today)
    line = quote.product.line
    registration = (
        normalise_registration(quote.inputs["registration_number"]) if line == ProductLine.MOTOR else ""
    )
    # Taking the number first locks the counter row until commit, which serialises issuance:
    # the overlap check below cannot race with another payment for the same vehicle.
    number = next_number("POL-M" if line == ProductLine.MOTOR else "POL-H")
    if registration and has_overlapping_cover(registration, start):
        raise FulfilmentError("Vehicle already has cover for this period")
    policy = Policy.objects.create(
        number=number,
        proposal=proposal,
        product=quote.product,
        customer=proposal.customer,
        agent=proposal.agent,
        previous_policy=previous,
        start_date=start,
        end_date=add_years(start, 1) - timedelta(days=1),
        vehicle_registration=registration,
        sum_insured=quote.sum_insured,
        net_premium=quote.net_premium,
        total_premium=quote.total_premium,
    )
    version = PolicyVersion.objects.create(
        policy=policy,
        version=1,
        effective_from=start,
        inputs=quote.inputs,
        breakdown=quote.breakdown,
        sum_insured=quote.sum_insured,
        net_premium=quote.net_premium,
        total_premium=quote.total_premium,
        reason="Renewal" if previous else "Issuance",
    )
    if previous:
        previous.status = PolicyStatus.RENEWED
        previous.save(update_fields=["status", "updated_at"])
    book_premium(
        policy,
        PremiumKind.RENEWAL if previous else PremiumKind.NEW,
        quote.net_premium,
        quote.tax_amount,
        commissionable=commission_services.commissionable_premium(quote.breakdown),
    )
    proposal.status = ProposalStatus.ISSUED
    proposal.save(update_fields=["status", "updated_at"])
    grant_view(policy, policy.customer, policy.agent)
    publish_event(
        "policy_issued",
        key=policy.number,
        data={
            "policy": policy.number,
            "product": policy.product.code,
            "start": str(policy.start_date),
            "end": str(policy.end_date),
            "net_premium": str(policy.net_premium),
            "renewal": previous is not None,
        },
    )
    transaction.on_commit(lambda: generate_policy_document.delay(version.pk, notify_customer=True))
    return policy


def book_premium(policy: Policy, kind: str, net, tax, *, commissionable=None) -> PremiumLedger:
    """Record written premium and accrue commission on it in the same transaction."""
    entry = PremiumLedger.objects.create(
        policy=policy,
        kind=kind,
        net_amount=to_money(net),
        tax_amount=to_money(tax),
        written_on=timezone.localdate(),
    )
    commission_services.accrue(entry, to_money(net if commissionable is None else commissionable))
    return entry
