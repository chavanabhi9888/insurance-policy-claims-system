from django.db import transaction
from django.utils import timezone

from .models import Notification, NotificationStatus
from .providers import PROVIDERS, DeliveryError
from .templates_catalogue import TEMPLATES


def notify(user, template: str, context: dict, *, channels=("EMAIL", "SMS"), attachment: str = "") -> list:
    """Persist messages now; deliver them only after the surrounding transaction commits."""
    from .tasks import send_notification

    subject, body = TEMPLATES[template]
    values = {"name": user.full_name, **context}
    created = []
    for channel in channels:
        if channel != "EMAIL" and not user.phone:
            continue
        item = Notification.objects.create(
            user=user,
            channel=channel,
            template=template,
            subject=subject.format(**values),
            body=body.format(**values),
            attachment=attachment if channel == "EMAIL" else "",
        )
        transaction.on_commit(lambda pk=item.pk: send_notification.delay(pk))
        created.append(item)
    return created


@transaction.atomic
def deliver(notification_id: int) -> None:
    item = Notification.objects.select_for_update(of=("self",)).select_related("user").get(pk=notification_id)
    if item.status == NotificationStatus.SENT:  # redelivered task
        return
    PROVIDERS[item.channel].send(item)
    item.status, item.sent_at, item.error = NotificationStatus.SENT, timezone.now(), ""
    item.attempts += 1
    item.save(update_fields=["status", "sent_at", "error", "attempts", "updated_at"])


def record_failure(notification_id: int, error: DeliveryError, *, final: bool) -> None:
    item = Notification.objects.get(pk=notification_id)
    item.attempts += 1
    item.error = str(error)[:255]
    if final:
        item.status = NotificationStatus.FAILED
    item.save(update_fields=["attempts", "error", "status", "updated_at"])
