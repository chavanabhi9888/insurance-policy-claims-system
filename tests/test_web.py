"""The server-rendered pages: the journeys a person clicks through, and who is kept out."""

from decimal import Decimal

import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.models import KYCStatus, Role, User
from apps.claims.models import Claim
from apps.endorsements.models import Endorsement
from apps.fraud.models import FraudFlag
from apps.policies.models import Policy, Proposal
from apps.quotes.models import Quote
from apps.web.selectors import cached_executive_summary
from apps.web.templatetags.web_extras import inr, tone, words
from tests import helpers
from tests.factories import PASSWORD, UserFactory

pytestmark = pytest.mark.django_db
HTMX = {"HTTP_HX_REQUEST": "true"}


@pytest.fixture
def policy(catalogue, customer, agent, motor_inputs):
    return helpers.issue(customer, catalogue["motor"], motor_inputs, agent=agent)


def as_user(client, user):
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    return client


def motor_form(motor_inputs, **extra):
    return {**motor_inputs, **extra}


def test_filters():
    assert inr(Decimal("1234567.5")) == "₹12,34,567.50"
    assert inr("-999") == "-₹999.00"
    assert inr(None) == "–"
    assert (tone("ACTIVE"), tone("REJECTED"), tone("SURVEY")) == ("good", "bad", "wait")
    assert words("DOCUMENTS_PENDING") == "Documents pending"


def test_public_pages_register_and_login(client):
    assert client.get("/").status_code == 200
    assert client.get("/app/").status_code == 302
    created = client.post(
        "/register/", {"full_name": "Neel", "email": "neel@example.test", "password": PASSWORD}
    )
    assert created.url == "/app/kyc/"
    assert client.post("/logout/").url == "/"
    wrong = client.post("/login/", {"email": "neel@example.test", "password": "nope"})
    assert "incorrect" in wrong.content.decode()
    assert client.post("/login/", {"email": "neel@example.test", "password": PASSWORD}).url == "/app/"
    assert client.get("/").url == "/app/"
    duplicate = client.post(
        "/register/", {"full_name": "Neel", "email": "neel@example.test", "password": PASSWORD}
    )
    assert "already exists" in duplicate.content.decode()


def test_login_is_rate_limited(client):
    for _ in range(10):
        client.post("/login/", {"email": "a@example.test", "password": "x"})
    blocked = client.post("/login/", {"email": "a@example.test", "password": "x"})
    assert "Too many attempts" in blocked.content.decode()


def test_buy_a_car_policy(client, catalogue, customer, motor_inputs, django_capture_on_commit_callbacks):
    as_user(client, customer)
    assert client.get("/app/quote/motor/").status_code == 200
    preview = client.post("/app/quote/motor/preview/", motor_form(motor_inputs), **HTMX)
    assert "Own damage premium" in preview.content.decode()
    assert not Quote.objects.exists()  # previewing saves nothing

    saved = client.post("/app/quote/motor/", motor_form(motor_inputs))
    quote = Quote.objects.get()
    assert saved.url == f"/app/quotes/{quote.pk}/"
    assert client.get(saved.url).status_code == 200
    bought = client.post(
        saved.url,
        {"start_date": timezone.localdate().isoformat(), "nominee_name": "N", "nominee_relation": "spouse"},
    )
    proposal = Proposal.objects.get()
    assert bought.url == f"/app/proposals/{proposal.pk}/"
    assert "Pay now" in client.get(bought.url).content.decode()

    with django_capture_on_commit_callbacks(execute=True):
        paid = client.post(f"/app/proposals/{proposal.pk}/pay/")
    policy = Policy.objects.get()
    assert paid.url == f"/app/policies/{policy.pk}/"
    assert mail.outbox
    for url in (paid.url, "/app/", "/app/policies/", "/app/payments/", "/app/claims/"):
        assert client.get(url).status_code == 200, url
    assert client.get(f"{paid.url}document/").status_code == 200
    found = client.get("/app/policies/?q=MH12", **HTMX).content.decode()
    assert policy.number in found and "<html" not in found


def test_health_quote_and_friendly_errors(client, catalogue, customer, health_inputs, motor_inputs):
    as_user(client, customer)
    member = health_inputs["members"][0]
    data = {
        "name_0": member["name"],
        "relation_0": "self",
        "dob_0": member["date_of_birth"],
        "sum_insured": "500000",
        "city": "Pune",
    }
    half = client.post("/app/quote/health/", {**data, "name_1": "Only a name"})
    assert "give both a name" in half.content.decode()
    assert client.post("/app/quote/health/", data).status_code == 302
    bad = client.post("/app/quote/motor/", motor_form(motor_inputs, ncb_years=15))
    assert "Claim-free years cannot exceed" in bad.content.decode()
    assert client.get("/app/quote/boat/").status_code == 404


def test_people_only_see_their_own_records(client, policy, other_customer, surveyor):
    as_user(client, other_customer)
    for url in (f"/app/policies/{policy.pk}/", f"/app/policies/{policy.pk}/document/"):
        assert client.get(url).status_code == 404
    assert policy.number not in client.get("/app/policies/").content.decode()
    assert client.get("/app/approvals/").status_code == 403
    as_user(client, surveyor)
    assert client.get("/app/quote/motor/").status_code == 403
    assert client.get("/app/").url == "/app/claims/"


def test_claim_journey_on_screen(client, policy, customer, officer, surveyor):
    as_user(client, customer)
    assert client.get(f"/app/policies/{policy.pk}/claim/").status_code == 200
    client.post(
        f"/app/policies/{policy.pk}/claim/",
        {
            "incident_date": timezone.localdate().isoformat(),
            "description": "Bumped",
            "provider_name": "City Motors",
            "claimed_amount": "30000",
        },
    )
    claim = Claim.objects.get()
    base = f"/app/claims/{claim.pk}"
    assert client.get(f"{base}/").status_code == 200
    refused = client.post(f"{base}/do/approve/", {}, **HTMX)
    assert "cannot do that" in refused.content.decode()

    as_user(client, officer)
    asked = client.post(f"{base}/do/request_documents/", **HTMX)
    assert "Claim updated" in asked.content.decode()
    early = client.post(f"{base}/do/assign_surveyor/", {"surveyor": surveyor.pk}, **HTMX)
    assert "Missing" in early.content.decode()

    as_user(client, customer)
    for kind in ("CLAIM_FORM", "DRIVING_LICENCE", "REPAIR_ESTIMATE"):
        reply = client.post(f"{base}/upload/", {"doc_type": kind, "file": helpers.upload()}, **HTMX)
        assert "Document uploaded" in reply.content.decode()
    document = claim.documents.first()
    assert client.get(f"{base}/documents/{document.pk}/").status_code == 200
    assert "Choose a document" in client.post(f"{base}/upload/", {}, **HTMX).content.decode()

    as_user(client, officer)
    for item in claim.documents.all():
        client.post(f"{base}/documents/{item.pk}/verify/", **HTMX)
    client.post(f"{base}/do/assign_surveyor/", {"surveyor": surveyor.pk}, **HTMX)
    as_user(client, surveyor)
    assert "Survey" in client.get(f"{base}/").content.decode()
    client.post(f"{base}/do/survey/", {"findings": "ok", "estimated_loss": "25000"}, **HTMX)
    as_user(client, officer)
    client.post(f"{base}/do/approve/", {}, **HTMX)
    client.post(f"{base}/do/settle/", {"payout_reference": "WEB-1"}, **HTMX)
    plain = client.post(f"{base}/do/close/")  # without JavaScript it redirects
    assert plain.url == f"{base}/"
    claim = Claim.objects.get()
    assert (claim.status, claim.settled_amount) == ("CLOSED", Decimal("24000.00"))
    assert client.get("/app/claims/?status=CLOSED", **HTMX).status_code == 200
    assert client.post(f"{base}/do/explode/").status_code == 404


def test_change_cover_and_approve_it(client, policy, customer, underwriter):
    as_user(client, customer)
    client.post(f"/app/policies/{policy.pk}/change/", {"change": "ADD_ADDON:ENGINE_PROTECT"})
    change = Endorsement.objects.get()
    as_user(client, underwriter)
    assert client.get("/app/").url == "/app/approvals/"
    assert policy.number in client.get("/app/approvals/").content.decode()
    decided = client.post(f"/app/approvals/change/{change.pk}/", {"decision": "approve"}, **HTMX)
    assert "Done: approved" in decided.content.decode()
    again = client.post(f"/app/approvals/change/{change.pk}/", {"decision": "approve"}, **HTMX)
    assert "not awaiting" in again.content.decode()
    as_user(client, customer)
    assert "Pay (demo)" in client.get(f"/app/policies/{policy.pk}/").content.decode()
    client.post(f"/app/changes/{change.pk}/pay/")
    change.refresh_from_db()
    assert change.status == "APPLIED"


def test_identity_check_and_fraud_queue(client, policy, underwriter, officer):
    newcomer = UserFactory()
    as_user(client, newcomer)
    client.post(
        "/app/kyc/",
        {
            "pan": "ABCDE1234F",
            "aadhaar_last4": "1234",
            "date_of_birth": "1990-01-01",
            "address": "1 Road",
            "city": "Pune",
            "pincode": "411001",
        },
    )
    as_user(client, underwriter)
    client.post(f"/app/approvals/kyc/{newcomer.pk}/", {"decision": "approve"}, **HTMX)
    assert User.objects.get(pk=newcomer.pk).kyc_status == KYCStatus.VERIFIED

    claim = helpers.make_claim(policy)
    flag = FraudFlag.objects.create(claim=claim, rule_code="X", severity="HIGH", detail="Looks odd")
    as_user(client, officer)
    assert "Looks odd" in client.get("/app/approvals/").content.decode()
    refused = client.post(f"/app/approvals/kyc/{newcomer.pk}/", {"decision": "approve"}, **HTMX)
    assert "cannot do that" in refused.content.decode()
    client.post(f"/app/approvals/flag/{flag.pk}/", {"decision": "approve"}, **HTMX)
    flag.refresh_from_db()
    assert flag.status == "CLEARED"


def test_executive_and_agent_home(client, policy, admin_user, agent):
    as_user(client, admin_user)
    page = client.get("/app/").content.decode()
    assert "Business at a glance" in page and "Top agents" in page and agent.full_name in page
    as_user(client, agent)
    assert "Recent commission" in client.get("/app/").content.decode()
    assert "Customer&#x27;s email" in client.get("/app/quote/motor/").content.decode()
    assert agent.role == Role.AGENT


# ---------- speed ----------
def test_dashboard_figures_are_cached_briefly(client, admin_user, settings, django_assert_num_queries):
    settings.EXECUTIVE_SUMMARY_TTL = 60
    as_user(client, admin_user)
    assert client.get("/app/").status_code == 200  # fills the cache
    # a second view only needs the session and the user, none of the report queries
    with django_assert_num_queries(0):
        cached_executive_summary()
    assert client.get("/app/").status_code == 200


def test_dashboard_cache_can_be_switched_off(admin_user, settings):
    from django.core.cache import cache

    settings.EXECUTIVE_SUMMARY_TTL = 0
    cached_executive_summary()
    assert cache.get("web:executive-summary") is None


def test_sessions_are_served_from_the_cache():
    from django.conf import settings as live

    assert live.SESSION_ENGINE == "django.contrib.sessions.backends.cached_db"


def test_nginx_compresses_text_and_caches_hashed_files_for_a_year():
    from pathlib import Path

    conf = (Path(__file__).resolve().parent.parent / "docker/nginx/default.conf").read_text()
    assert "gzip on;" in conf
    assert "expires 1y;" in conf and "immutable" in conf
