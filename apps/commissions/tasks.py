from datetime import date, timedelta

from celery import shared_task
from django.utils import timezone

from . import services


@shared_task
def generate_monthly_statements(period: str | None = None) -> int:
    """Defaults to the previous calendar month."""
    target = date.fromisoformat(period) if period else timezone.localdate().replace(day=1) - timedelta(days=1)
    return len(services.generate_statements(target))
