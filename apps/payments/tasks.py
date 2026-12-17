import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.common.exceptions import DomainError

from . import services
from .gateway import GatewayError, get_gateway
from .models import Payment, PaymentStatus, Refund, RefundStatus

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=5)
def process_refund(self, refund_id: int) -> None:
    try:
        services.execute_refund(refund_id)
    except GatewayError as exc:
        # Stays PENDING; reconciliation picks it up again if retries run out.
        raise self.retry(exc=exc, countdown=60 * 2**self.request.retries) from exc


@shared_task
def reconcile_payments(older_than_minutes: int = 15) -> dict:
    """Heal missed webhooks by asking the gateway what really happened."""
    cutoff = timezone.now() - timedelta(minutes=older_than_minutes)
    floor = timezone.now() - timedelta(days=3)
    gateway = get_gateway()
    summary = {"captured": 0, "errors": 0, "refunds_retried": 0}
    pending = Payment.objects.filter(
        status__in=[PaymentStatus.CREATED, PaymentStatus.FAILED], created_at__range=(floor, cutoff)
    )
    for order_id in list(pending.values_list("gateway_order_id", flat=True)):
        try:
            result = gateway.fetch_captured_payment(order_id)
            if result:
                services.apply_capture(order_id=order_id, gateway_payment_id=result[0], amount=result[1])
                summary["captured"] += 1
        except DomainError:
            logger.exception("reconciliation failed", extra={"order_id": order_id})
            summary["errors"] += 1
    for refund_id in Refund.objects.filter(status=RefundStatus.PENDING, created_at__lte=cutoff).values_list(
        "pk", flat=True
    ):
        process_refund.delay(refund_id)
        summary["refunds_retried"] += 1
    logger.info("payment reconciliation finished", extra=summary)
    return summary
