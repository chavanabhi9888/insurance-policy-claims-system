import threading
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connections
from django.utils import timezone

from apps.accounts.models import Role
from apps.claims import rules, services
from apps.claims.models import Claim, ClaimStatus
from apps.claims.tasks import flag_sla_breaches
from apps.common.exceptions import ConflictError, DomainError, ForbiddenError
from apps.notifications.models import Notification
from apps.policies.models import Policy
from tests import helpers
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def policy(catalogue, customer, agent, motor_inputs):
    return helpers.issue(customer, catalogue["motor"], motor_inputs, agent=agent)


def two_claims_on_different_days(policy, amount="50000"):
    """Same-day claims on one policy are (rightly) held as duplicates, so separate them."""
    start = policy.start_date - timedelta(days=5)
    Policy.objects.filter(pk=policy.pk).update(start_date=start)
    policy.versions.update(effective_from=start)
    policy.refresh_from_db()
    today = timezone.localdate()
    return [
        helpers.make_claim(policy, amount=amount, incident_date=day)
        for day in (today, today - timedelta(days=1))
    ]


def test_motor_deductions_and_cap():
    inputs = {"engine_cc": 1197, "addons": []}
    assert rules.net_of_deductions("MOTOR", inputs, Decimal("10000")) == Decimal("7000.00")
    assert (
        rules.net_of_deductions("MOTOR", {"engine_cc": 2000, "addons": ["ZERO_DEP"]}, Decimal("10000"))
        == 8000
    )
    assert rules.net_of_deductions("MOTOR", inputs, Decimal("500")) == 0
    assert rules.max_payable("HEALTH", {}, Decimal("900"), Decimal("1000"), Decimal("400")) == Decimal(
        "600.00"
    )
    assert rules.missing_documents("HEALTH", {"CLAIM_FORM"}) == ["DISCHARGE_SUMMARY", "HOSPITAL_BILL"]


def test_full_lifecycle_over_the_api(api, policy, customer, other_customer, officer, surveyor, agent):
    client = api(customer)
    created = client.post(
        "/api/v1/claims",
        {
            "policy_id": policy.pk,
            "incident_date": timezone.localdate().isoformat(),
            "description": "Collision",
            "provider_name": "  city   motors ",
            "claimed_amount": "60000",
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["provider_name"] == "City Motors"
    base = f"/api/v1/claims/{created.data['id']}"

    stranger = UserFactory(role=Role.SURVEYOR)
    assert api(other_customer).get(base).status_code == 404
    assert api(stranger).get(base).status_code == 404
    assert api(surveyor).get(base).status_code == 404
    assert api(agent).get(base).status_code == 200
    assert client.post(f"{base}/approve").status_code == 403

    assert api(officer).post(f"{base}/request-documents").data["status"] == "DOCUMENTS_PENDING"
    early = api(officer).post(f"{base}/assign-surveyor", {"surveyor_id": surveyor.pk}, format="json")
    assert early.data["error"]["code"] == "documents_missing"

    document_ids = []
    for doc_type in ("CLAIM_FORM", "DRIVING_LICENCE", "REPAIR_ESTIMATE"):
        uploaded = client.post(
            f"{base}/documents", {"doc_type": doc_type, "file": helpers.upload()}, format="multipart"
        )
        assert uploaded.status_code == 201, uploaded.data
        document_ids.append(uploaded.data["id"])
    assert len(client.get(f"{base}/documents").data) == 3
    assert client.get(f"{base}/documents/{document_ids[0]}/download").status_code == 200
    assert api(other_customer).get(f"{base}/documents/{document_ids[0]}/download").status_code == 404

    assigned = api(officer).post(f"{base}/assign-surveyor", {"surveyor_id": surveyor.pk}, format="json")
    assert assigned.data["status"] == "SURVEY", assigned.data
    assert api(surveyor).get("/api/v1/claims").data["count"] == 1
    surveyed = api(surveyor).post(
        f"{base}/survey", {"findings": "Bumper and lamp", "estimated_loss": "50000"}, format="json"
    )
    assert surveyed.data["status"] == "ASSESSMENT"

    unverified = api(officer).post(f"{base}/approve", {}, format="json")
    assert unverified.data["error"]["code"] == "documents_unverified"
    for document_id in document_ids:
        assert api(officer).post(f"{base}/documents/{document_id}/verify").data["verified"] is True
    too_much = api(officer).post(f"{base}/approve", {"amount": "50000"}, format="json")
    assert too_much.data["error"]["code"] == "exceeds_payable"

    approved = api(officer).post(f"{base}/approve", {}, format="json")
    # zero-dep bought: only the 1000 deductible applies
    assert approved.data["approved_amount"] == "49000.00"
    settled = api(officer).post(f"{base}/settle", {"payout_reference": "NEFT-1"}, format="json")
    assert settled.data["settled_amount"] == "49000.00"
    assert api(officer).post(f"{base}/close").data["status"] == "CLOSED"
    assert api(officer).post(f"{base}/close").data["error"]["code"] == "invalid_transition"

    timeline = client.get(f"{base}/timeline").data
    assert [e["to_status"] for e in timeline] == [
        "FNOL",
        "DOCUMENTS_PENDING",
        "SURVEY",
        "ASSESSMENT",
        "APPROVED",
        "SETTLED",
        "CLOSED",
    ]
    history = api(officer).get(f"{base}/history").data
    assert any(c["field"] == "approved_amount" for row in history for c in row["changes"])
    assert client.get(f"{base}/history").status_code == 403
    assert Notification.objects.filter(template="claim_status", user=customer).exists()


def test_status_cannot_be_assigned_directly(policy):
    claim = helpers.make_claim(policy)
    with pytest.raises(AttributeError):
        claim.status = ClaimStatus.APPROVED


def test_incident_must_be_within_cover(policy):
    with pytest.raises(DomainError, match="outside"):
        helpers.make_claim(policy, incident_date=policy.start_date - timedelta(days=1))
    with pytest.raises(DomainError, match="outside"):
        helpers.make_claim(policy, incident_date=timezone.localdate() + timedelta(days=1))


def test_reject_withdraw_and_reassign(policy, customer, other_customer, officer, surveyor):
    rejected = services.reject_claim(claim=helpers.make_claim(policy), actor=officer, reason="Not covered")
    assert rejected.status == ClaimStatus.REJECTED
    with pytest.raises(ConflictError):
        services.add_document(claim=rejected, actor=customer, doc_type="OTHER", upload=helpers.upload())

    claim = helpers.make_claim(policy)
    with pytest.raises(ForbiddenError):
        services.withdraw_claim(claim=claim, actor=other_customer)
    assert services.withdraw_claim(claim=claim, actor=customer).status == ClaimStatus.CLOSED

    third = helpers.make_claim(policy)
    services.request_documents(claim=third, actor=officer)
    for doc_type in rules.REQUIRED_DOCUMENTS["MOTOR"]:
        services.add_document(claim=third, actor=customer, doc_type=doc_type, upload=helpers.upload())
    services.assign_surveyor(claim=third, actor=officer, surveyor=surveyor)
    second = UserFactory(role=Role.SURVEYOR)
    services.assign_surveyor(claim=third, actor=officer, surveyor=second)
    assert not surveyor.has_perm("claims.view_claim", third)
    assert second.has_perm("claims.view_claim", third)
    with pytest.raises(ForbiddenError):
        services.submit_survey(claim=third, actor=surveyor, findings="x", estimated_loss="1")
    with pytest.raises(DomainError, match="active surveyor"):
        services.assign_surveyor(claim=third, actor=officer, surveyor=officer)


def test_authority_limit(policy, officer, surveyor, underwriter, settings):
    settings.CLAIM_OFFICER_AUTHORITY_LIMIT = 1000
    claim = helpers.advance_to_assessment(helpers.make_claim(policy), officer, surveyor)
    with pytest.raises(ForbiddenError, match="authority"):
        services.approve_claim(claim=claim, actor=officer)
    assert services.approve_claim(claim=claim, actor=underwriter).status == ClaimStatus.APPROVED


def test_payout_reference_cannot_be_reused(policy, officer, surveyor):
    first, second = (
        helpers.advance_to_assessment(c, officer, surveyor) for c in two_claims_on_different_days(policy)
    )
    for claim in (first, second):
        services.approve_claim(claim=claim, actor=officer)
    services.settle_claim(claim=first, actor=officer, payout_reference="R1")
    with pytest.raises(ConflictError):
        services.settle_claim(claim=second, actor=officer, payout_reference="R1")


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("a.exe", b"MZ", "unsupported_file_type"),
        ("a.pdf", b"<script>", "file_content_mismatch"),
        ("noextension", b"%PDF-", "unsupported_file_type"),
    ],
)
def test_upload_validation(policy, customer, name, content, code):
    claim = helpers.make_claim(policy)
    with pytest.raises(DomainError) as error:
        services.add_document(
            claim=claim, actor=customer, doc_type="OTHER", upload=helpers.upload(name, content)
        )
    assert error.value.code == code


def test_upload_size_limit(policy, customer, settings):
    settings.CLAIM_DOCUMENT_MAX_BYTES = 4
    with pytest.raises(DomainError, match="too large"):
        services.add_document(
            claim=helpers.make_claim(policy), actor=customer, doc_type="OTHER", upload=helpers.upload()
        )


def test_sla_breach_is_flagged_once(policy, officer):
    claim = helpers.make_claim(policy)
    assert flag_sla_breaches() == 0
    Claim.objects.filter(pk=claim.pk).update(sla_due_at=timezone.now() - timedelta(hours=1))
    assert flag_sla_breaches() == 1
    assert flag_sla_breaches() == 0
    assert Notification.objects.filter(template="claim_sla_breach", user=officer).count() == 1


def _race(*calls):
    """Run callables simultaneously, each on its own database connection."""
    barrier, outcomes = threading.Barrier(len(calls)), []

    def run(call):
        try:
            barrier.wait(timeout=10)
            call()
            outcomes.append("ok")
        except DomainError as exc:
            outcomes.append(exc.code)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(c,)) for c in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return sorted(outcomes)


@pytest.mark.django_db(transaction=True)
def test_concurrent_approvals_cannot_exceed_sum_insured(policy, officer, surveyor, underwriter):
    claims = [
        helpers.advance_to_assessment(c, officer, surveyor, estimate="400000")
        for c in two_claims_on_different_days(policy, amount="400000")
    ]
    amount = Decimal("399000")  # each fits alone in the 560000 IDV, both together do not
    outcomes = _race(
        *[lambda c=c: services.approve_claim(claim=c, actor=underwriter, amount=amount) for c in claims]
    )
    assert outcomes == ["exceeds_payable", "ok"]
    assert services.committed_amount(policy.pk) == amount


@pytest.mark.django_db(transaction=True)
def test_concurrent_double_approval_of_one_claim(policy, officer, surveyor):
    claim = helpers.advance_to_assessment(helpers.make_claim(policy), officer, surveyor)
    outcomes = _race(*[lambda: services.approve_claim(claim=claim, actor=officer) for _ in range(2)])
    assert outcomes == ["invalid_transition", "ok"]
