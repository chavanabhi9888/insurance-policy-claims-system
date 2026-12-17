import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.notifications.services import notify

from .models import Claim

logger = logging.getLogger(__name__)


@shared_task
def flag_sla_breaches() -> int:
    """Mark overdue claims once. skip_locked lets overlapping runs share the work safely."""
    with transaction.atomic():
        overdue = list(
            Claim.objects.select_for_update(skip_locked=True).filter(
                sla_due_at__lt=timezone.now(), sla_breached_at__isnull=True
            )[:500]
        )
        officers = list(User.objects.filter(role=Role.CLAIMS_OFFICER, is_active=True))
        for claim in overdue:
            claim.sla_breached_at = timezone.now()
            claim.save(update_fields=["sla_breached_at", "updated_at"])
            logger.warning("claim SLA breached", extra={"claim": claim.number, "status": claim.status})
            for officer in officers:
                notify(
                    officer,
                    "claim_sla_breach",
                    {"number": claim.number, "status": claim.status},
                    channels=("EMAIL",),
                )
    return len(overdue)
