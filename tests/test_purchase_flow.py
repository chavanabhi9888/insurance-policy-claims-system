import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.models import KYCStatus
from apps.notifications.models import Notification
from apps.payments.gateway import MockGateway, sign, to_paise
from apps.payments.models import Payment, PaymentStatus, Refund, WebhookEvent
from apps.payments.tasks import reconcile_payments
from apps.policies import services as policy_services
from apps.policies.models import Policy, PremiumLedger, ProposalStatus
from tests import helpers

pytestmark = pytest.mark.django_db
WEBHOOK = "/api/v1/payments/webhook/razorpay"


def send_webhook(
    api,
    payment,
    *,
    event="payment.captured",
    event_id="evt_1",
    amount=None,
    pay_id="pay_1",
    secret="test-webhook-secret",
):
    body = json.dumps(
        {
            "event": event,
            "payload": {
                "payment": {
                    "entity": {
                        "id": pay_id,
                        "order_id": payment.gateway_order_id,
                        "amount": amount or to_paise(payment.amount),
                    }
                }
            },
        }
    ).encode()
    return api().generic(
        "POST",
        WEBHOOK,
        body,
        content_type="application/json",
        HTTP_X_RAZORPAY_SIGNATURE=sign(body, secret),
        HTTP_X_RAZORPAY_EVENT_ID=event_id,
    )


@pytest.fixture
def pending_payment(catalogue, customer, motor_inputs):
    proposal = helpers.make_proposal(helpers.make_quote(customer, catalogue["motor"], motor_inputs))
    return policy_services.start_payment(proposal=proposal)


def test_end_to_end_over_the_api(
    api, catalogue, customer, other_customer, motor_inputs, django_capture_on_commit_callbacks
):
    client = api(customer)
    quote = client.post(
        "/api/v1/quotes", {"product": "private-car", "motor": motor_inputs}, format="json"
    ).data
    proposal = client.post(
        "/api/v1/proposals",
        {
            "quote_id": quote["id"],
            "start_date": timezone.localdate().isoformat(),
            "nominee_name": "N",
            "nominee_relation": "spouse",
        },
        format="json",
    )
    assert proposal.status_code == 201, proposal.data
    order = client.post(f"/api/v1/proposals/{proposal.data['id']}/pay").data
    assert order["amount"] == quote["total_premium"]
    assert client.post(f"/api/v1/proposals/{proposal.data['id']}/pay").data["id"] == order["id"]

    with django_capture_on_commit_callbacks(execute=True):
        paid = client.post(f"/api/v1/payments/{order['id']}/simulate-capture")
    assert paid.status_code == 200, paid.data
    assert paid.data["status"] == "CAPTURED"

    policy = Policy.objects.get()
    assert policy.number.startswith("POL-M-")
    assert policy.end_date > policy.start_date
    assert PremiumLedger.objects.get().net_amount == policy.net_premium
    document = client.get(f"/api/v1/policies/{policy.pk}/document")
    assert document.status_code == 200
    assert b"".join(document.streaming_content).startswith(b"%PDF")
    assert mail.outbox[0].attachments[0][0].endswith(".pdf")
    assert set(Notification.objects.values_list("channel", "status")) == {("EMAIL", "SENT"), ("SMS", "SENT")}

    assert client.get("/api/v1/policies").data["count"] == 1
    assert client.get(f"/api/v1/policies/{policy.pk}/versions").data["count"] == 1
    assert client.get("/api/v1/notifications").data["count"] == 2
    assert client.get("/api/v1/payments").data["count"] == 1
    other = api(other_customer)
    for path in ("", "/document", "/versions"):
        assert other.get(f"/api/v1/policies/{policy.pk}{path}").status_code == 404
    assert other.post(f"/api/v1/payments/{order['id']}/simulate-capture").status_code == 404


def test_webhook_is_idempotent(api, pending_payment):
    first = send_webhook(api, pending_payment)
    assert first.data == {"outcome": "captured"}
    assert send_webhook(api, pending_payment).data == {"outcome": "duplicate"}
    # same charge delivered under a new event id still has one effect
    assert send_webhook(api, pending_payment, event_id="evt_2").data == {"outcome": "captured"}
    assert Policy.objects.count() == 1
    assert WebhookEvent.objects.count() == 2


def test_webhook_rejects_bad_signature_and_payload(api, pending_payment, settings):
    assert send_webhook(api, pending_payment, secret="wrong").data["error"]["code"] == "invalid_signature"
    settings.RAZORPAY_WEBHOOK_SECRET = ""
    assert send_webhook(api, pending_payment, secret="").status_code == 400
    settings.RAZORPAY_WEBHOOK_SECRET = "s"
    body = b"not json"
    response = api().generic(
        "POST", WEBHOOK, body, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=sign(body, "s")
    )
    assert response.data["error"]["code"] == "malformed_payload"
    assert not Policy.objects.exists()


def test_webhook_amount_mismatch_and_failure(api, pending_payment):
    assert send_webhook(api, pending_payment, amount=100).data == {"outcome": "amount_mismatch"}
    failed = send_webhook(api, pending_payment, event="payment.failed", event_id="evt_f")
    assert failed.data == {"outcome": "marked_failed"}
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.FAILED
    assert (
        send_webhook(api, pending_payment, event="order.paid", event_id="evt_o").data["outcome"] == "ignored"
    )
    # a later successful retry on the same order is honoured
    assert send_webhook(api, pending_payment, event_id="evt_ok").data == {"outcome": "captured"}


def test_reconciliation_heals_missed_webhook(pending_payment):
    MockGateway.captured[pending_payment.gateway_order_id] = ("pay_missed", pending_payment.amount)
    Payment.objects.update(created_at=timezone.now() - timedelta(hours=1))
    assert reconcile_payments()["captured"] == 1
    assert reconcile_payments()["captured"] == 0
    assert Policy.objects.count() == 1


def test_payment_for_unfulfillable_proposal_is_refunded(pending_payment, django_capture_on_commit_callbacks):
    from apps.policies.models import Proposal

    Proposal.objects.update(status=ProposalStatus.REJECTED)
    with django_capture_on_commit_callbacks(execute=True):
        helpers.pay(pending_payment)
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.REFUNDED
    assert Refund.objects.get().amount == pending_payment.amount
    assert not Policy.objects.exists()


def test_refund_cannot_exceed_payment(pending_payment):
    from apps.common.exceptions import DomainError
    from apps.payments import services

    with pytest.raises(DomainError):
        services.request_refund(payment=pending_payment, amount=Decimal("1"), reason="x", idempotency_key="a")
    helpers.pay(pending_payment)
    services.request_refund(
        payment=pending_payment, amount=pending_payment.amount, reason="x", idempotency_key="b"
    )
    with pytest.raises(DomainError):
        services.request_refund(payment=pending_payment, amount=Decimal("1"), reason="x", idempotency_key="c")


def test_referred_proposal_needs_underwriter(api, catalogue, customer, underwriter, health_inputs):
    health_inputs["sum_insured"] = "2500000"
    proposal = helpers.make_proposal(helpers.make_quote(customer, catalogue["health"], health_inputs))
    assert proposal.status == ProposalStatus.UNDERWRITING_REVIEW
    assert api(customer).post(f"/api/v1/proposals/{proposal.pk}/pay").data["error"]["code"] == "not_payable"
    url = f"/api/v1/proposals/{proposal.pk}/review"
    assert api(customer).post(url, {"approve": True}, format="json").status_code == 403
    approved = api(underwriter).post(url, {"approve": True, "note": "ok"}, format="json")
    assert approved.data["status"] == ProposalStatus.PAYMENT_PENDING
    assert api(underwriter).post(url, {"approve": False}, format="json").status_code == 409
    assert api(customer).get(f"/api/v1/proposals/{proposal.pk}").status_code == 200


def test_proposal_guards(api, catalogue, customer, motor_inputs):
    from apps.common.exceptions import DomainError

    quote = helpers.make_quote(customer, catalogue["motor"], motor_inputs)
    with pytest.raises(DomainError, match="Start date"):
        helpers.make_proposal(quote, start_date=timezone.localdate() - timedelta(days=1))
    customer.kyc_status = KYCStatus.PENDING
    customer.save()
    with pytest.raises(DomainError, match="KYC"):
        helpers.make_proposal(quote)
    customer.kyc_status = KYCStatus.VERIFIED
    customer.save()
    quote.valid_until = timezone.localdate() - timedelta(days=1)
    quote.save()
    with pytest.raises(DomainError, match="expired"):
        helpers.make_proposal(quote)


def test_vehicle_cannot_be_double_insured(catalogue, customer, motor_inputs):
    from apps.common.exceptions import ConflictError

    helpers.issue(customer, catalogue["motor"], motor_inputs)
    second = helpers.make_quote(customer, catalogue["motor"], motor_inputs)
    with pytest.raises(ConflictError, match="already has cover"):
        helpers.make_proposal(second)


def test_notification_failure_is_recorded(customer, monkeypatch):
    from apps.notifications.services import notify

    customer.phone = "9"
    customer.save()
    item = notify(customer, "refund_initiated", {"amount": 1, "reason": "x"}, channels=("SMS",))[0]
    customer.phone = ""
    customer.save()
    from apps.notifications.tasks import send_notification

    # let eager mode walk the whole retry chain instead of raising on the first retry
    monkeypatch.setattr(send_notification.app.conf, "task_eager_propagates", False)
    send_notification.apply(args=[item.pk])
    item.refresh_from_db()
    assert item.status == "FAILED"
    assert item.attempts == 4


def test_razorpay_adapter(monkeypatch, settings):
    from apps.payments import gateway

    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "rzp_test_x", "secret"
    calls = []

    class Reply:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    def fake(method, url, **kwargs):
        calls.append((method, url, kwargs.get("json")))
        if url.endswith("/payments"):
            return Reply({"items": [{"status": "captured", "id": "pay_9", "amount": 1050}]})
        return Reply({"id": "x_1"})

    monkeypatch.setattr(gateway.requests, "request", fake)
    client = gateway.get_gateway()
    assert client.create_order(Decimal("10.50"), "INR", "r") == "x_1"
    assert calls[0][2]["amount"] == 1050
    assert client.fetch_captured_payment("o") == ("pay_9", Decimal("10.50"))
    assert client.refund("pay_9", Decimal("1"), "k") == "x_1"

    def broken(*args, **kwargs):
        raise gateway.requests.ConnectionError("down")

    monkeypatch.setattr(gateway.requests, "request", broken)
    with pytest.raises(gateway.GatewayError):
        client.create_order(Decimal("1"), "INR", "r")


def test_mock_gateway_must_be_opted_into(settings):
    from django.core.exceptions import ImproperlyConfigured

    from apps.payments.gateway import get_gateway

    settings.PAYMENTS_ALLOW_MOCK = False
    with pytest.raises(ImproperlyConfigured):
        get_gateway()


@pytest.mark.parametrize("second_start_offset", [0, 3])
def test_second_payment_for_same_vehicle_is_refunded(
    catalogue, customer, motor_inputs, second_start_offset, django_capture_on_commit_callbacks
):
    """Both proposals were valid when made; only the first one paid may be issued."""
    today = timezone.localdate()
    payments = []
    for offset in (0, second_start_offset):
        quote = helpers.make_quote(customer, catalogue["motor"], motor_inputs)
        proposal = helpers.make_proposal(quote, start_date=today + timedelta(days=offset))
        payments.append(policy_services.start_payment(proposal=proposal))
    with django_capture_on_commit_callbacks(execute=True):
        for payment in payments:
            helpers.pay(payment)
    assert Policy.objects.count() == 1
    payments[1].refresh_from_db()
    assert payments[1].status == PaymentStatus.REFUNDED
