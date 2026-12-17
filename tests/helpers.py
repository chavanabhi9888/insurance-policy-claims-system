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


# --- claims -----------------------------------------------------------------
PDF = b"%PDF-1.4 sample"


def upload(name="doc.pdf", content=PDF):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(name, content)


def make_claim(policy, amount="50000", provider="City Motors", incident_date=None):
    from apps.claims import services as claims

    return claims.register_claim(
        policy=policy,
        actor=policy.customer,
        incident_date=incident_date or timezone.localdate(),
        description="Rear-ended at a signal",
        provider_name=provider,
        claimed_amount=amount,
    )


def advance_to_assessment(claim, officer, surveyor, estimate="50000"):
    from apps.claims import services as claims
    from apps.claims.rules import REQUIRED_DOCUMENTS

    claims.request_documents(claim=claim, actor=officer)
    for doc_type in REQUIRED_DOCUMENTS[claim.policy.product.line]:
        document = claims.add_document(claim=claim, actor=claim.claimant, doc_type=doc_type, upload=upload())
        claims.verify_document(document=document, actor=officer)
    claims.assign_surveyor(claim=claim, actor=officer, surveyor=surveyor)
    return claims.submit_survey(claim=claim, actor=surveyor, findings="Verified", estimated_loss=estimate)
