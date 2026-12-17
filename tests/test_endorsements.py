from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.common.exceptions import ConflictError, DomainError
from apps.endorsements import services
from apps.endorsements.calculations import ChangeError, apply_change, pro_rata
from apps.endorsements.models import EndorsementStatus
from apps.payments.models import Payment, PaymentStatus, Refund
from apps.policies.models import PremiumLedger
from tests import helpers

pytestmark = pytest.mark.django_db


def test_pro_rata():
    start, end = date(2026, 1, 1), date(2026, 12, 31)
    assert pro_rata(D("1000"), D("1365"), start, start, end) == D("365.00")
    assert pro_rata(D("1000"), D("1365"), end, start, end) == D("1.00")
    assert pro_rata(D("1365"), D("1000"), date(2026, 7, 2), start, end) == D("-183.00")
    with pytest.raises(ChangeError):
        pro_rata(D("1"), D("2"), date(2027, 1, 1), start, end)


def test_apply_change_is_pure_and_validates():
    inputs = {"addons": ["RSA"], "members": [{"a": 1}, {"a": 2}]}
    assert apply_change("HEALTH", inputs, "REMOVE_MEMBER", {"member_index": 0})["members"] == [{"a": 2}]
    assert apply_change("MOTOR", inputs, "REMOVE_ADDON", {"addon": "RSA"})["addons"] == []
    assert inputs == {"addons": ["RSA"], "members": [{"a": 1}, {"a": 2}]}
    for line, kind, data in [
        ("MOTOR", "ADD_ADDON", {"addon": "RSA"}),
        ("MOTOR", "REMOVE_ADDON", {"addon": "X"}),
        ("MOTOR", "ADD_MEMBER", {"member": {}}),
        ("HEALTH", "REMOVE_MEMBER", {"member_index": 9}),
        ("HEALTH", "NOPE", {}),
    ]:
        with pytest.raises(ChangeError):
            apply_change(line, inputs, kind, data)


@pytest.fixture
def policy(catalogue, customer, agent, motor_inputs):
    return helpers.issue(customer, catalogue["motor"], motor_inputs, agent=agent)


def request(api, user, policy, kind, changes, days=0):
    return api(user).post(
        "/api/v1/endorsements",
        {
            "policy_id": policy.pk,
            "endorsement_type": kind,
            "effective_date": (timezone.localdate() + timedelta(days=days)).isoformat(),
            "changes": changes,
        },
        format="json",
    )


def test_additional_premium_flow(
    api, policy, customer, other_customer, underwriter, django_capture_on_commit_callbacks
):
    created = request(api, customer, policy, "ADD_ADDON", {"addon": "ENGINE_PROTECT"})
    assert created.status_code == 201, created.data
    base = f"/api/v1/endorsements/{created.data['id']}"
    assert D(created.data["premium_delta_total"]) > 0
    assert api(other_customer).get(base).status_code == 404
    assert request(api, customer, policy, "REMOVE_ADDON", {"addon": "RSA"}).status_code == 409
    assert api(customer).post(f"{base}/pay").data["error"]["code"] == "not_payable"
    assert api(customer).post(f"{base}/approve").status_code == 403
    assert api(underwriter).post(f"{base}/approve").data["status"] == "PAYMENT_PENDING"

    order = api(customer).post(f"{base}/pay")
    assert order.data["amount"] == created.data["premium_delta_total"]
    with django_capture_on_commit_callbacks(execute=True):
        api(customer).post(f"/api/v1/payments/{order.data['id']}/simulate-capture")
    policy.refresh_from_db()
    assert policy.current_version == 2
    assert policy.versions.get(version=2).document
    assert PremiumLedger.objects.filter(kind="ENDORSEMENT").get().net_amount > 0
    assert policy.commission_entries.count() == 2
    assert api(customer).get("/api/v1/endorsements").data["results"][0]["status"] == "APPLIED"


def test_return_premium_is_refunded(api, policy, customer, underwriter, django_capture_on_commit_callbacks):
    created = request(api, customer, policy, "REMOVE_ADDON", {"addon": "ZERO_DEP"}, days=30)
    owed = -D(created.data["premium_delta_total"])
    assert owed > 0
    with django_capture_on_commit_callbacks(execute=True):
        approved = api(underwriter).post(f"/api/v1/endorsements/{created.data['id']}/approve")
    assert approved.data["status"] == EndorsementStatus.APPLIED
    assert Refund.objects.get().amount == owed
    assert Payment.objects.get().status == PaymentStatus.PARTIALLY_REFUNDED
    assert policy.commission_entries.filter(amount__lt=0).exists()  # clawback


def test_reject_and_guards(api, policy, customer, underwriter):
    created = request(api, customer, policy, "CHANGE_CITY", {"city": "Nashik"})
    rejected = api(underwriter).post(
        f"/api/v1/endorsements/{created.data['id']}/reject", {"note": "proof needed"}, format="json"
    )
    assert rejected.data["status"] == "REJECTED"
    assert api(underwriter).post(f"/api/v1/endorsements/{created.data['id']}/approve").status_code == 409
    missing = request(api, customer, policy, "CHANGE_CITY", {})
    assert missing.status_code == 400
    with pytest.raises(DomainError, match="Effective date"):
        services.request_endorsement(
            policy=policy,
            actor=customer,
            endorsement_type="CHANGE_CITY",
            changes={"city": "Delhi"},
            effective_date=policy.end_date + timedelta(days=1),
        )
    with pytest.raises(DomainError, match="between"):
        services.request_endorsement(
            policy=policy,
            actor=customer,
            endorsement_type="CHANGE_SUM_INSURED",
            changes={"sum_insured": "100"},
            effective_date=timezone.localdate(),
        )


def test_stale_endorsement_payment_is_refunded(
    api, policy, customer, underwriter, django_capture_on_commit_callbacks
):
    endorsement = services.request_endorsement(
        policy=policy,
        actor=customer,
        endorsement_type="ADD_ADDON",
        changes={"addon": "ENGINE_PROTECT"},
        effective_date=timezone.localdate(),
    )
    services.review_endorsement(endorsement=endorsement, reviewer=underwriter, approve=True)
    payment = services.start_payment(endorsement=endorsement)
    policy.status = "CANCELLED"
    policy.save()
    with django_capture_on_commit_callbacks(execute=True):
        helpers.pay(payment)
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.REFUNDED
    with pytest.raises(DomainError, match="active"):
        services.request_endorsement(
            policy=policy,
            actor=customer,
            endorsement_type="CHANGE_CITY",
            changes={"city": "Delhi"},
            effective_date=timezone.localdate(),
        )
    assert ConflictError.status_code == 409


def test_health_member_endorsement(catalogue, customer, underwriter, health_inputs):
    policy = helpers.issue(customer, catalogue["health"], health_inputs)
    child = {"name": "Kid", "relation": "child", "date_of_birth": "2018-05-05"}
    endorsement = services.request_endorsement(
        policy=policy,
        actor=customer,
        endorsement_type="ADD_MEMBER",
        changes={"member": child},
        effective_date=timezone.localdate(),
    )
    assert endorsement.premium_delta_total > 0
    assert endorsement.premium_delta_tax == 0
