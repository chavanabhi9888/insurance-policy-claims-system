from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.claims import services as claim_services
from apps.claims.models import Claim
from apps.common.exceptions import ConflictError
from apps.events import publishers
from apps.events import services as events
from apps.events.models import OutboxEvent
from apps.events.tasks import relay_outbox
from apps.fraud.models import FraudFlag
from apps.fraud.rules import ClaimFacts, Thresholds, evaluate
from apps.policies.models import Policy
from tests import helpers

pytestmark = pytest.mark.django_db
LIMITS = Thresholds(early_claim_days=30, repeat_provider=3, frequent_claims=3)


@pytest.fixture(autouse=True)
def _reset_bus():
    publishers.InMemoryPublisher.published.clear()


@pytest.fixture
def policy(catalogue, customer, agent, motor_inputs):
    return helpers.issue(customer, catalogue["motor"], motor_inputs, agent=agent)


@pytest.mark.parametrize(
    ("facts", "codes"),
    [
        (ClaimFacts(31, 0, 2, 2), []),
        (ClaimFacts(30, 0, 1, 1), ["EARLY_CLAIM"]),
        (ClaimFacts(100, 1, 1, 1), ["DUPLICATE_CLAIM"]),
        (ClaimFacts(100, 0, 3, 3), ["REPEAT_PROVIDER", "HIGH_FREQUENCY"]),
    ],
)
def test_fraud_rules(facts, codes):
    assert [hit.code for hit in evaluate(facts, LIMITS)] == codes


def test_duplicate_claim_holds_approval(
    api, policy, officer, surveyor, customer, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        helpers.make_claim(policy)
        second = helpers.make_claim(policy)
    assert set(second.fraud_flags.values_list("rule_code", flat=True)) == {"EARLY_CLAIM", "DUPLICATE_CLAIM"}
    claim = helpers.advance_to_assessment(second, officer, surveyor)
    with pytest.raises(ConflictError) as error:
        claim_services.approve_claim(claim=claim, actor=officer)
    assert error.value.code == "fraud_hold"

    flag = FraudFlag.objects.get(claim=second, rule_code="DUPLICATE_CLAIM")
    url = f"/api/v1/fraud/flags/{flag.pk}/review"
    body = {"status": "CLEARED", "note": "Two separate incidents"}
    assert api(customer).get("/api/v1/fraud/flags").status_code == 403
    assert api(officer).post(url, body, format="json").data["status"] == "CLEARED"
    assert api(officer).post(url, body, format="json").status_code == 409
    assert api(officer).get("/api/v1/fraud/flags?status=OPEN").data["count"] >= 1
    assert claim_services.approve_claim(claim=claim, actor=officer).status == "APPROVED"


def test_outbox_records_and_relays_domain_events(policy, officer, surveyor):
    claim = helpers.advance_to_assessment(helpers.make_claim(policy), officer, surveyor)
    claim_services.approve_claim(claim=claim, actor=officer)
    claim_services.settle_claim(claim=claim, actor=officer, payout_reference="N-1")
    expected = ["quote_created", "policy_issued", "claim_registered", "claim_settled"]
    assert list(OutboxEvent.objects.values_list("event_type", flat=True)) == expected

    assert relay_outbox() == 4
    assert relay_outbox() == 0
    topic, key, envelope = publishers.InMemoryPublisher.published[1]
    assert (topic, key) == ("insurance.policy_issued", policy.number)
    assert envelope["event_id"] and envelope["data"]["policy"] == policy.number
    assert policy.customer.email not in str(publishers.InMemoryPublisher.published)


def test_relay_keeps_order_when_broker_fails(policy, monkeypatch):
    class Broken:
        def publish(self, *args):
            raise ConnectionError("broker down")

    monkeypatch.setattr(events, "get_publisher", lambda: Broken())
    assert events.relay_pending() == 0
    first, second = OutboxEvent.objects.all()
    assert (first.attempts, second.attempts) == (1, 0)
    assert "broker down" in first.last_error

    def unreachable():
        raise ConnectionError("no brokers")

    monkeypatch.setattr(events, "get_publisher", unreachable)
    assert events.relay_pending() == 0
    OutboxEvent.objects.update(attempts=events.MAX_ATTEMPTS)
    assert events.relay_pending() == 0


def test_event_rolls_back_with_its_transaction(policy):
    before = OutboxEvent.objects.count()
    with pytest.raises(RuntimeError), transaction.atomic():
        events.publish_event("x", key="k", data={})
        raise RuntimeError("business failure")
    assert OutboxEvent.objects.count() == before


@pytest.mark.django_db(transaction=True)
def test_publish_outside_transaction_is_refused():
    with pytest.raises(RuntimeError, match="inside"):
        events.publish_event("x", key="k", data={})


def test_reports(api, policy, officer, surveyor, underwriter, customer):
    claim = helpers.advance_to_assessment(helpers.make_claim(policy), officer, surveyor)
    claim_services.approve_claim(claim=claim, actor=officer)
    client = api(underwriter)

    gwp = client.get("/api/v1/reports/gwp").data
    assert D(gwp["total"]) == policy.net_premium
    loss = client.get("/api/v1/reports/loss-ratio").data["rows"][0]
    assert loss["incurred_claims"] == "49000.00"
    assert D(loss["loss_ratio_percent"]) > 100
    tat = client.get("/api/v1/reports/claims-tat").data["rows"][0]
    assert tat["claims"] == 1 and tat["avg_hours_to_decision"] is not None
    assert tat["avg_hours_to_settlement"] is None

    end = timezone.localdate() - timedelta(days=1)
    Policy.objects.filter(pk=policy.pk).update(start_date=end - timedelta(days=364), end_date=end)
    renewal = client.get("/api/v1/reports/renewal-ratio").data["rows"][0]
    assert (renewal["due"], renewal["renewed"], renewal["renewal_ratio_percent"]) == (1, 0, "0.00")

    assert set(client.get("/api/v1/reports/dashboard").data) >= {"gwp", "loss_ratio", "claims_tat"}
    assert client.get("/api/v1/reports/gwp?from_date=2030-01-01&to_date=2020-01-01").status_code == 400
    assert api(customer).get("/api/v1/reports/dashboard").status_code == 403


def test_seed_command_is_idempotent(db):
    call_command("seed_data")
    call_command("seed_data")
    assert Policy.objects.count() == 8
    assert Claim.objects.filter(status="SETTLED").count() == 1
    assert User.objects.count() == 13


def test_seed_refuses_without_mock_gateway(db, settings):
    from django.core.management.base import CommandError

    settings.PAYMENTS_ALLOW_MOCK = False
    with pytest.raises(CommandError):
        call_command("seed_data")


# --- N+1 guards: query counts must not grow with the number of rows -------------
@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/policies",
        "/api/v1/claims",
        "/api/v1/quotes",
        "/api/v1/payments",
        "/api/v1/reports/dashboard",
        "/api/v1/fraud/flags",
        "/api/v1/commissions/entries",
    ],
)
def test_no_n_plus_one(api, admin_user, catalogue, agent, motor_inputs, django_assert_max_num_queries, url):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from tests.factories import CustomerFactory

    def add(number):
        inputs = {**motor_inputs, "registration_number": f"MH12ZZ{number:04d}"}
        helpers.make_claim(helpers.issue(CustomerFactory(), catalogue["motor"], inputs, agent=agent))

    def count():
        with CaptureQueriesContext(connection) as context:
            assert api(admin_user).get(url).status_code == 200
        return len(context)

    add(1)
    baseline = count()
    add(2)
    add(3)
    assert count() == baseline
