from django.db import transaction
from django.utils import timezone

from .models import NumberSequence


@transaction.atomic
def next_number(prefix: str) -> str:
    """Return e.g. ``POL-M-2026-000001``.

    The counter row is locked until the surrounding transaction commits, so numbers are
    unique and have no gaps: a rollback also rolls the counter back.
    """
    key = f"{prefix}-{timezone.localdate().year}"
    NumberSequence.objects.get_or_create(key=key)
    sequence = NumberSequence.objects.select_for_update().get(key=key)
    sequence.last_value += 1
    sequence.save(update_fields=["last_value"])
    return f"{key}-{sequence.last_value:06d}"
