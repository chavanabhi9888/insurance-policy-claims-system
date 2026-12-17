from apps.accounts.models import Role
from apps.common.access import visible_to

from .models import Quote

QUOTE_STAFF = (Role.ADMIN, Role.UNDERWRITER)


def quotes_for(user):
    queryset = Quote.objects.select_related("product", "customer", "agent")
    return visible_to(queryset, user, staff_roles=QUOTE_STAFF)
