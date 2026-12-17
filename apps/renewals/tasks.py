import logging

from celery import shared_task

from . import services

logger = logging.getLogger(__name__)


@shared_task
def send_renewal_reminders() -> int:
    sent = services.send_reminders()
    logger.info("renewal reminders sent", extra={"count": sent})
    return sent


@shared_task
def process_expiries() -> dict:
    result = services.process_expiries()
    logger.info("policy expiries processed", extra=result)
    return result
