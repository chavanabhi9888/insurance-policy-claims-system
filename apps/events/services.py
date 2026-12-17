"""Transactional outbox.

The event row commits with the business change, so an event is never lost and never describes
a change that rolled back. A relay publishes it afterwards: delivery is at least once, and
consumers de-duplicate on ``event_id``.
"""

import logging

from django.db import connection, transaction
from django.utils import timezone

from .models import OutboxEvent
from .publishers import get_publisher

logger = logging.getLogger(__name__)
TOPIC_PREFIX = "insurance."
MAX_ATTEMPTS = 20  # beyond this an event is parked for a human instead of blocking the queue


def publish_event(event_type: str, *, key: str, data: dict) -> OutboxEvent:
    if not connection.in_atomic_block:
        raise RuntimeError("publish_event must run inside the business transaction.")
    return OutboxEvent.objects.create(event_type=event_type, key=key, payload=data)


def relay_pending(batch_size: int = 100) -> int:
    published = 0
    with transaction.atomic():
        pending = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(published_at__isnull=True, attempts__lt=MAX_ATTEMPTS)
            .order_by("created_at")[:batch_size]
        )
        if not pending:
            return 0
        try:
            publisher = get_publisher()
        except Exception:
            logger.exception("event broker unavailable")
            return 0
        for event in pending:
            envelope = {
                "event_id": str(event.pk),
                "event_type": event.event_type,
                "schema_version": 1,
                "occurred_at": event.created_at.isoformat(),
                "data": event.payload,
            }
            try:
                publisher.publish(TOPIC_PREFIX + event.event_type, event.key, envelope)
            except Exception as exc:
                event.attempts += 1
                event.last_error = str(exc)[:255]
                event.save(update_fields=["attempts", "last_error"])
                logger.exception("event publish failed", extra={"event_id": str(event.pk)})
                break  # keep ordering: retry this one before sending later events
            event.published_at = timezone.now()
            event.save(update_fields=["published_at"])
            published += 1
    return published
