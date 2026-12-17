from celery import shared_task

from . import services
from .providers import DeliveryError


@shared_task(bind=True, max_retries=3)
def send_notification(self, notification_id: int) -> None:
    try:
        services.deliver(notification_id)
    except DeliveryError as exc:
        final = self.request.retries >= self.max_retries
        services.record_failure(notification_id, exc, final=final)
        if not final:
            raise self.retry(exc=exc, countdown=30 * 2**self.request.retries) from exc
