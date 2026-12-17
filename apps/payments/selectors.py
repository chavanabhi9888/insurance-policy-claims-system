from apps.accounts.models import Role
from apps.common.access import visible_to

from .models import Payment, Refund

PAYMENT_STAFF = (Role.ADMIN, Role.UNDERWRITER)


def payments_for(user):
    queryset = Payment.objects.prefetch_related("refunds")
    return visible_to(queryset, user, staff_roles=PAYMENT_STAFF)


def refunds_for(user):
    return Refund.objects.filter(payment__in=payments_for(user)).select_related("payment")
