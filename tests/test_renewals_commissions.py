from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.commissions import services as commissions
from apps.commissions.models import CommissionEntry, PayoutStatement
from apps.commissions.tasks import generate_monthly_statements
from apps.common.exceptions import ConflictError, DomainError
from apps.notifications.models import Notification
from apps.policies import services as policy_services
from apps.policies.models import Policy, PolicyStatus, PremiumLedger
from apps.renewals import rules, services
from apps.renewals.models import RenewalNotice
from apps.renewals.tasks import process_expiries, send_renewal_reminders
from tests import helpers

pytestmark = pytest.mark.django_db


@pytest.fixture
def policy(catalogue, customer, agent, motor_inputs):
    return helpers.issue(customer, catalogue["motor"], motor_inputs, agent=agent)


def expire_in(policy, days):
    """Shift the policy term so that it ends ``days`` from today."""
    end = timezone.localdate() + timedelta(days=days)
    Policy.objects.filter(pk=policy.pk).update(end_date=end, start_date=end - timedelta(days=364))
    policy.refresh_from_db()
    return policy


@pytest.mark.parametrize(
    ("current", "claim", "days", "expected"),
    [(0, False, 0, 1), (3, False, -10, 4), (5, False, 0, 5), (4, True, 0, 0), (4, False, 91, 0)],
)
def test_ncb_carry_forward(current, claim, days, expected):
    assert rules.next_ncb_years(current, had_claim=claim, days_since_expiry=days) == expected


@pytest.mark.parametrize(
    ("left", "bucket"), [(31, None), (30, 30), (16, 30), (15, 15), (7, 7), (0, 7), (-1, None)]
)
def test_reminder_buckets(left, bucket):
    assert rules.reminder_bucket(left) == bucket


def test_reminders_are_sent_once_per_bucket(policy):
    expire_in(policy, 28)
    assert send_renewal_reminders() == 1
    assert send_renewal_reminders() == 0
    expire_in(policy, 6)
    assert send_renewal_reminders() == 1
    assert sorted(RenewalNotice.objects.values_list("days_before", flat=True)) == [7, 30]
    assert Notification.objects.filter(template="renewal_reminder", channel="WHATSAPP").count() == 2


def test_expiry_then_lapse(policy):
    expire_in(policy, -1)
    assert process_expiries() == {"expired": 1, "lapsed": 0}
    expire_in(policy, -91)
    assert process_expiries() == {"expired": 0, "lapsed": 1}
    policy.refresh_from_db()
    assert policy.status == PolicyStatus.LAPSED
    with pytest.raises(ConflictError):
        services.create_renewal_quote(policy=policy)


def test_renewal_end_to_end(api, policy, customer, agent, other_customer):
    assert api(customer).post(f"/api/v1/renewals/{policy.pk}/quote").data["error"]["code"] == "too_early"
    expire_in(policy, 10)
    assert api(customer).get("/api/v1/renewals/due").data["count"] == 1
    assert api(other_customer).post(f"/api/v1/renewals/{policy.pk}/quote").status_code == 404
    response = api(customer).post(f"/api/v1/renewals/{policy.pk}/quote")
    assert response.status_code == 201, response.data
    assert response.data["inputs"]["ncb_years"] == 2  # carried from 1 to 2

    quote = policy.renewal_quotes.get()
    start = policy.end_date + timedelta(days=1)
    with pytest.raises(DomainError, match="must start on"):
        helpers.make_proposal(quote, start_date=timezone.localdate())
    proposal = helpers.make_proposal(quote, start_date=start)
    with pytest.raises(ConflictError, match="already in progress"):
        services.create_renewal_quote(policy=policy)
    helpers.pay(policy_services.start_payment(proposal=proposal))
    policy.refresh_from_db()
    renewal = policy.renewal
    assert policy.status == PolicyStatus.RENEWED
    assert renewal.start_date == start
    assert PremiumLedger.objects.filter(policy=renewal, kind="RENEWAL").exists()
    assert CommissionEntry.objects.get(policy=renewal).rate_percent == D("12")


def test_claim_after_quote_forces_requote(policy):
    expire_in(policy, 5)
    quote = services.create_renewal_quote(policy=policy)
    helpers.make_claim(policy)
    with pytest.raises(DomainError) as error:
        helpers.make_proposal(quote, start_date=policy.end_date + timedelta(days=1))
    assert error.value.code == "requote_required"
    assert services.create_renewal_quote(policy=policy).inputs["ncb_years"] == 0


def test_commission_statement_cycle(api, policy, agent, admin_user, customer):
    entry = CommissionEntry.objects.get()
    version = policy.versions.get()
    # third party premium earns nothing
    assert entry.base_amount == commissions.commissionable_premium(version.breakdown) < policy.net_premium
    assert entry.amount == (entry.base_amount * D("0.15")).quantize(D("0.01"))

    admin = api(admin_user)
    period = timezone.localdate().isoformat()
    created = admin.post("/api/v1/commissions/statements/generate", {"period": period}, format="json")
    assert created.status_code == 201
    assert D(created.data[0]["net_amount"]) == entry.amount - D(created.data[0]["tds_amount"])
    again = admin.post("/api/v1/commissions/statements/generate", {"period": period}, format="json")
    assert again.data == []
    url = f"/api/v1/commissions/statements/{created.data[0]['id']}/pay"
    assert api(agent).post(url, {"reference": "X"}, format="json").status_code == 403
    assert admin.post(url, {"reference": "X"}, format="json").data["status"] == "PAID"
    assert admin.post(url, {"reference": "Y"}, format="json").status_code == 409
    assert api(agent).get("/api/v1/commissions/statements").data["count"] == 1
    assert api(agent).get("/api/v1/commissions/entries").data["count"] == 1
    assert api(customer).get("/api/v1/commissions/entries").status_code == 403
    assert admin.get("/api/v1/commissions/rules").data["count"] == 4
    assert generate_monthly_statements() == 0
    assert PayoutStatement.objects.count() == 1
    assert commissions.month_bounds(timezone.localdate().replace(month=12, day=5))[1].month == 1
