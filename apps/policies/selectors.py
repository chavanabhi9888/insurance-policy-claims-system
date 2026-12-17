from apps.accounts.models import Role
from apps.common.access import visible_to

from .models import Policy, Proposal

POLICY_STAFF = (Role.ADMIN, Role.UNDERWRITER, Role.CLAIMS_OFFICER)


def proposals_for(user):
    queryset = Proposal.objects.select_related("quote__product", "customer", "policy")
    return visible_to(queryset, user, staff_roles=POLICY_STAFF)


def policies_for(user):
    queryset = Policy.objects.select_related("product", "customer")
    return visible_to(queryset, user, staff_roles=POLICY_STAFF)
