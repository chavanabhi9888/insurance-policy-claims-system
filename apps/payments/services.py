import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.common.access import grant_view
from apps.common.exceptions import ConflictError, DomainError
from apps.common.money import ZERO
from apps.notifications.services import notify

from . import handlers
from .gateway import get_gateway
from .models import Payment, PaymentStatus, Refund, RefundStatus

logger = logging.getLogger(__name__)


@transaction.atomic
def create_order(*, purpose: str, reference_id: int, customer, amount: Decimal, agent=None) -> Payment:
    """Idempotent: an open order for the same reference and amount is reused."""
    existing = (
        Payment.objects.select_for_update()
        .filter(purpose=purpose, reference_id=reference_id, status=PaymentStatus.CREATED)
        .first()
    )
    if existing and existing.amount == amount:
        return existing
    if existing:
        existing.status = PaymentStatus.FAILED
        existing.save(update_fields=["status", "updated_at"])
    order_id = get_gateway().create_order(amount, "INR", f"{purpose}-{reference_id}")
    payment = Payment.objects.create(
        purpose=purpose,
        reference_id=reference_id,
        customer=customer,
        amount=amount,
        gateway_order_id=order_id,
    )
    grant_view(payment, customer, agent)
    return payment


@transaction.atomic
def apply_capture(*, order_id: str, gateway_payment_id: str, amount: Decimal) -> Payment:
    """Single entry point for webhooks, reconciliation and simulation. Safe to call repeatedly."""
    payment = Payment.objects.select_for_update().filter(gateway_order_id=order_id).first()
    if payment is None:
        raise DomainError("Unknown order.", code="unknown_order")
    if payment.gateway_payment_id == gateway_payment_id:
        return payment
    if payment.gateway_payment_id:
        # A second successful charge on one order: nothing to deliver for it, so flag for finance.
        logger.error(
            "duplicate capture on order", extra={"order_id": order_id, "payment_id": gateway_payment_id}
        )
        raise ConflictError("Order already paid.", code="order_already_paid")
    if amount != payment.amount:
        logger.error("capture amount mismatch", extra={"order_id": order_id})
        raise DomainError("Captured amount does not match the order.", code="amount_mismatch")

    payment.status = PaymentStatus.CAPTURED
    payment.gateway_payment_id = gateway_payment_id
    payment.captured_at = timezone.now()
    payment.save(update_fields=["status", "gateway_payment_id", "captured_at", "updated_at"])
    try:
        with transaction.atomic():
            handlers.fulfil(payment)
    except handlers.FulfilmentError as exc:
        logger.warning("fulfilment failed, refunding", extra={"order_id": order_id, "reason": str(exc)})
        request_refund(
            payment=payment,
            amount=payment.amount,
            reason=str(exc),
            idempotency_key=f"unfulfilled-{payment.pk}",
        )
    return payment


@transaction.atomic
def mark_failed(*, order_id: str) -> None:
    Payment.objects.filter(gateway_order_id=order_id, status=PaymentStatus.CREATED).update(
        status=PaymentStatus.FAILED, updated_at=timezone.now()
    )


@transaction.atomic
def request_refund(*, payment: Payment, amount: Decimal, reason: str, idempotency_key: str) -> Refund:
    from .tasks import process_refund

    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    existing = Refund.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing
    if payment.gateway_payment_id is None:
        raise DomainError("Only captured payments can be refunded.", code="not_captured")
    already = payment.refunds.aggregate(total=Sum("amount"))["total"] or ZERO
    if amount <= 0 or already + amount > payment.amount:
        raise DomainError("Refund exceeds the captured amount.", code="refund_exceeds_payment")
    refund = Refund.objects.create(
        payment=payment, amount=amount, reason=reason[:100], idempotency_key=idempotency_key
    )
    notify(payment.customer, "refund_initiated", {"amount": amount, "reason": reason})
    transaction.on_commit(lambda: process_refund.delay(refund.pk))
    return refund


@transaction.atomic
def execute_refund(refund_id: int) -> Refund:
    refund = Refund.objects.select_for_update().get(pk=refund_id)
    if refund.status == RefundStatus.PROCESSED:
        return refund
    payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
    # The idempotency key lets the gateway drop a repeat if we crash before committing.
    refund.gateway_refund_id = get_gateway().refund(
        payment.gateway_payment_id, refund.amount, refund.idempotency_key
    )
    refund.status = RefundStatus.PROCESSED
    refund.save(update_fields=["gateway_refund_id", "status", "updated_at"])
    done = payment.refunds.filter(status=RefundStatus.PROCESSED).aggregate(total=Sum("amount"))["total"]
    payment.status = PaymentStatus.REFUNDED if done == payment.amount else PaymentStatus.PARTIALLY_REFUNDED
    payment.save(update_fields=["status", "updated_at"])
    return refund
