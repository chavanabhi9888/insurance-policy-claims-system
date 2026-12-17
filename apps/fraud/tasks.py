from celery import shared_task


@shared_task
def screen_claim(claim_id: int) -> int:
    # imported lazily: claims -> fraud.tasks -> fraud.services -> claims
    from apps.claims.models import Claim

    from . import services

    claim = Claim.objects.select_related("policy").get(pk=claim_id)
    return len(services.screen(claim))
