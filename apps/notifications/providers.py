"""Delivery adapters. SMS and WhatsApp are mocks: swap in a real vendor behind the same ``send``."""

import logging

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)


class DeliveryError(Exception):
    pass


class EmailProvider:
    def send(self, notification) -> None:
        message = EmailMessage(
            notification.subject, notification.body, settings.DEFAULT_FROM_EMAIL, [notification.user.email]
        )
        try:
            if notification.attachment:
                with default_storage.open(notification.attachment, "rb") as handle:
                    message.attach(
                        notification.attachment.rsplit("/", 1)[-1], handle.read(), "application/pdf"
                    )
            message.send()
        except OSError as exc:  # SMTP errors subclass OSError
            raise DeliveryError(str(exc)) from exc


class MockTextProvider:
    def __init__(self, channel: str):
        self.channel = channel

    def send(self, notification) -> None:
        if not notification.user.phone:
            raise DeliveryError("User has no phone number.")
        logger.info(
            "mock message delivered",
            extra={
                "channel": self.channel,
                "template": notification.template,
                "to_user": notification.user_id,
            },
        )


PROVIDERS = {
    "EMAIL": EmailProvider(),
    "SMS": MockTextProvider("SMS"),
    "WHATSAPP": MockTextProvider("WHATSAPP"),
}
