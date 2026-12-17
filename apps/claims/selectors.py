from apps.accounts.models import Role
from apps.common.access import visible_to

from .models import Claim

CLAIM_STAFF = (Role.ADMIN, Role.CLAIMS_OFFICER, Role.UNDERWRITER)


def claims_for(user):
    queryset = Claim.objects.select_related("policy__product", "claimant", "surveyor")
    return visible_to(queryset, user, staff_roles=CLAIM_STAFF)


def audit_trail(claim: Claim) -> list[dict]:
    """Field-level changes between consecutive history snapshots."""
    records = list(claim.history.select_related("history_user").order_by("history_date", "history_id"))
    trail = []
    for previous, record in zip([None, *records], records, strict=False):
        changes = []
        if previous:
            changes = [
                {"field": c.field, "old": str(c.old), "new": str(c.new)}
                for c in record.diff_against(previous).changes
                if c.field != "updated_at"
            ]
        trail.append(
            {
                "at": record.history_date,
                "by": record.history_user.email if record.history_user else None,
                "action": record.get_history_type_display(),
                "changes": changes,
            }
        )
    return trail
