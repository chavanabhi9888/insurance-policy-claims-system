import hashlib
import json
import logging

from django.db import transaction

from apps.common.exceptions import DomainError

from . import services
from .gateway import from_paise
from .models import WebhookEvent

logger = logging.getLogger(__name__)


def _process(event_type: str, payload: dict) -> str:
    if event_type not in ("payment.captured", "payment.failed"):
        return "ignored"
    try:
        entity = payload["payload"]["payment"]["entity"]
        order_id, payment_id, amount = entity["order_id"], entity["id"], from_paise(entity["amount"])
    except (KeyError, TypeError, ValueError) as exc:
        raise DomainError("Malformed webhook payload.", code="malformed_payload") from exc
    if event_type == "payment.failed":
        services.mark_failed(order_id=order_id)
        return "marked_failed"
    try:
        with transaction.atomic():
            services.apply_capture(order_id=order_id, gateway_payment_id=payment_id, amount=amount)
    except DomainError as exc:
        # Retrying cannot fix a business mismatch: record it and acknowledge.
        return exc.code[:30]
    return "captured"


@transaction.atomic
def handle_webhook(body: bytes, event_id: str | None) -> str:
    """Exactly-once effect: the event row and its side effects commit (or roll back) together."""
    try:
        payload = json.loads(body)
        event_type = str(payload["event"])
    except (ValueError, KeyError, TypeError) as exc:
        raise DomainError("Malformed webhook payload.", code="malformed_payload") from exc
    event_id = (event_id or hashlib.sha256(body).hexdigest())[:100]
    # A concurrent duplicate blocks on the unique index until we commit, then finds the row.
    event, created = WebhookEvent.objects.get_or_create(
        event_id=event_id, defaults={"event_type": event_type[:60], "outcome": "processing"}
    )
    if not created:
        return "duplicate"
    event.outcome = _process(event_type, payload)
    event.save(update_fields=["outcome"])
    return event.outcome
