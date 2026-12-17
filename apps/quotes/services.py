from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.common.access import grant_view
from apps.common.exceptions import DomainError, ForbiddenError
from apps.common.numbering import next_number
from apps.events.services import publish_event
from apps.products import selectors as product_selectors
from apps.products.models import Product

from . import rating
from .models import Quote


def resolve_customer(actor: User, customer_email: str | None) -> tuple[User, User | None]:
    """Return (customer, agent) for a sale initiated by ``actor``."""
    if actor.role == Role.CUSTOMER:
        if customer_email and customer_email.lower() != actor.email:
            raise ForbiddenError("Customers can only request quotes for themselves.")
        return actor, None
    if actor.role not in (Role.AGENT, Role.ADMIN):
        raise ForbiddenError("Your role cannot sell policies.")
    if not customer_email:
        raise DomainError("customer_email is required.", code="customer_required")
    customer = User.objects.filter(email__iexact=customer_email, role=Role.CUSTOMER, is_active=True).first()
    if customer is None:
        raise DomainError("No active customer with this email.", code="customer_not_found")
    return customer, actor if actor.role == Role.AGENT else None


@transaction.atomic
def create_quote(
    *, product: Product, customer: User, agent: User | None, inputs: dict, as_of=None, previous_policy=None
) -> Quote:
    today = timezone.localdate()
    table = product_selectors.current_rate_table(product, today)
    rated_on = as_of or today  # renewals are rated as at the start of the new cover
    result = rating.rate(product, table, inputs, rated_on)
    quote = Quote.objects.create(
        number=next_number("QTE"),
        product=product,
        rate_table=table,
        customer=customer,
        agent=agent,
        inputs=inputs,
        breakdown=result.as_dict(),
        sum_insured=result.sum_insured,
        net_premium=result.net_premium,
        tax_amount=result.tax_amount,
        total_premium=result.total_premium,
        rated_on=rated_on,
        previous_policy=previous_policy,
        valid_until=today + timedelta(days=settings.QUOTE_VALIDITY_DAYS),
    )
    grant_view(quote, customer, agent)
    publish_event(
        "quote_created",
        key=quote.number,
        data={
            "quote": quote.number,
            "product": product.code,
            "total_premium": str(quote.total_premium),
            "renewal": previous_policy is not None,
        },
    )
    return quote
