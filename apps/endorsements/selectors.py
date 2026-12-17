from apps.accounts.models import Role
from apps.common.access import visible_to

from .models import Endorsement

ENDORSEMENT_STAFF = (Role.ADMIN, Role.UNDERWRITER)


def endorsements_for(user):
    queryset = Endorsement.objects.select_related("policy")
    return visible_to(queryset, user, staff_roles=ENDORSEMENT_STAFF)
