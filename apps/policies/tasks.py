from celery import shared_task

from apps.notifications.services import notify

from .documents import build_schedule
from .models import PolicyVersion


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def generate_policy_document(version_id: int, notify_customer: bool = False) -> None:
    version = PolicyVersion.objects.select_related("policy__customer", "policy__product").get(pk=version_id)
    if version.document:  # redelivered task: do not regenerate or email twice
        return
    build_schedule(version)
    if notify_customer:
        policy = version.policy
        notify(
            policy.customer,
            "policy_issued",
            {
                "number": policy.number,
                "start": policy.start_date,
                "end": policy.end_date,
                "total": version.total_premium,
            },
            attachment=version.document.name,
        )
