"""Drive the real purchase flow through services, for tests that need an issued policy."""

import uuid

from django.utils import timezone

from apps.payments import services as payments
from apps.policies import services as policies
from apps.quotes import services as quotes


def make_quote(customer, product, inputs, agent=None):
    return quotes.create_quote(product=product, customer=customer, agent=agent, inputs=inputs)


def make_proposal(quote, start_date=None):
    return policies.create_proposal(
        quote=quote,
        start_date=start_date or timezone.localdate(),
        nominee_name="Nominee",
        nominee_relation="spouse",
    )


def pay(payment):
    return payments.apply_capture(
        order_id=payment.gateway_order_id,
        gateway_payment_id=f"pay_{uuid.uuid4().hex[:12]}",
        amount=payment.amount,
    )


def issue(customer, product, inputs, agent=None):
    proposal = make_proposal(make_quote(customer, product, inputs, agent))
    pay(policies.start_payment(proposal=proposal))
    proposal.refresh_from_db()
    return proposal.policy
