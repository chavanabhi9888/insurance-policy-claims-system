"""Server-rendered pages. Thin, like the API views: selectors to read, services to write."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts import services as accounts
from apps.accounts.models import KYCStatus, Role, User
from apps.claims import selectors as claim_selectors
from apps.claims import services as claims
from apps.claims.models import ClaimStatus
from apps.claims.rules import REQUIRED_DOCUMENTS
from apps.claims.views import ClaimViewSet
from apps.commissions.models import CommissionEntry, PayoutStatement
from apps.common.exceptions import DomainError
from apps.endorsements import selectors as endorsement_selectors
from apps.endorsements import services as endorsements
from apps.fraud import services as fraud
from apps.fraud.models import FraudFlag
from apps.payments import selectors as payment_selectors
from apps.payments import services as payments
from apps.payments.gateway import MockGateway, get_gateway
from apps.policies import selectors as policy_selectors
from apps.policies import services as policies
from apps.policies.models import PolicyStatus, ProposalStatus
from apps.products import selectors as product_selectors
from apps.products.models import Product
from apps.quotes import rating
from apps.quotes import selectors as quote_selectors
from apps.quotes import services as quotes
from apps.quotes.serializers import to_json
from apps.renewals import rules as renewal_rules
from apps.renewals import services as renewals

from . import forms
from .selectors import cached_executive_summary
from .utils import error_text, page

SELLERS = (Role.CUSTOMER, Role.AGENT, Role.ADMIN)
PRODUCTS = {
    "motor": ("private-car", forms.MotorQuoteForm),
    "health": ("family-health", forms.HealthQuoteForm),
}
LOGIN_ATTEMPTS_PER_MINUTE = 10


# ---------- public ----------
def landing(request):
    return redirect("web:home") if request.user.is_authenticated else render(request, "web/landing.html")


def _too_many_attempts(request) -> bool:
    key = f"web-login:{request.headers.get('X-Real-IP') or request.META.get('REMOTE_ADDR')}"
    cache.add(key, 0, 60)
    return cache.incr(key) > LOGIN_ATTEMPTS_PER_MINUTE


def login_view(request):
    form = forms.LoginForm(request.POST or None)
    if request.method == "POST":
        if _too_many_attempts(request):
            form.add_error(None, "Too many attempts. Please wait a minute.")
        elif form.is_valid():
            user = authenticate(
                request,
                username=form.cleaned_data["email"],
                password=form.cleaned_data["password"],
            )
            if user:
                login(request, user)
                return redirect("web:home")
            form.add_error(None, "Email or password is incorrect.")
    return render(request, "web/login.html", {"form": form})


def register_view(request):
    form = forms.RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = accounts.register_user(**form.cleaned_data)
        except (DomainError, ValidationError) as exc:
            form.add_error(None, error_text(exc))
        else:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, "Welcome! Verify your identity to start buying.")
            return redirect("web:kyc")
    return render(request, "web/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("web:landing")


# ---------- home, per role ----------
@page()
def home(request):
    user = request.user
    if user.role == Role.ADMIN or user.is_superuser:
        summary = cached_executive_summary()
        # the gauge runs from 0% to 200%, so break-even sits in the middle
        meter = min(float(summary["loss_ratio"] or 0) / 2, 100)
        return render(request, "web/home_executive.html", {"summary": summary, "meter": round(meter, 1)})
    if user.role == Role.SURVEYOR:
        return redirect("web:claims")
    if user.role == Role.CLAIMS_OFFICER:
        return redirect("web:claims")
    if user.role == Role.UNDERWRITER:
        return redirect("web:approvals")

    context = {
        "policies": policy_selectors.policies_for(user).order_by("end_date")[:6],
        "claims": claim_selectors.claims_for(user).exclude(status=ClaimStatus.CLOSED)[:5],
        "pending": policy_selectors.proposals_for(user).filter(
            status__in=[ProposalStatus.PAYMENT_PENDING, ProposalStatus.UNDERWRITING_REVIEW]
        )[:5],
    }
    if user.role == Role.AGENT:
        context["commissions"] = CommissionEntry.objects.filter(agent=user).select_related("policy")[:8]
        context["statements"] = PayoutStatement.objects.filter(agent=user)[:6]
    return render(request, "web/home.html", context)


@page(Role.CUSTOMER)
def kyc(request):
    form = forms.KYCForm(request.POST or None, initial={"city": request.user.city})
    if request.method == "POST" and form.is_valid():
        accounts.submit_kyc(request.user, **form.cleaned_data)
        messages.success(request, "Thank you. Our team will verify your details shortly.")
        return redirect("web:home")
    return render(request, "web/kyc.html", {"form": form})


# ---------- quote -> proposal -> payment ----------
def _quote_form(request, kind):
    if kind not in PRODUCTS:
        raise Http404
    code, form_class = PRODUCTS[kind]
    product = get_object_or_404(Product, code=code, is_active=True)
    form = form_class(request.POST or None, selling=request.user.role != Role.CUSTOMER)
    return product, form


@page(*SELLERS)
def quote_new(request, kind):
    product, form = _quote_form(request, kind)
    if request.method == "POST" and form.is_valid():
        try:
            customer, agent = quotes.resolve_customer(request.user, form.cleaned_data.get("customer_email"))
            quote = quotes.create_quote(
                product=product, customer=customer, agent=agent, inputs=to_json(form.inputs())
            )
        except DomainError as exc:
            form.add_error(None, error_text(exc))
        else:
            return redirect("web:quote", quote.pk)
    return render(request, "web/quote_new.html", {"form": form, "kind": kind, "product": product})


@require_POST
@page(*SELLERS)
def quote_preview(request, kind):
    """HTMX: show the price while the form is being filled, without saving anything."""
    product, form = _quote_form(request, kind)
    context = {}
    if form.is_valid():
        today = timezone.localdate()
        try:
            table = product_selectors.current_rate_table(product, today)
            context["result"] = rating.rate(product, table, to_json(form.inputs()), today)
        except DomainError as exc:
            context["error"] = exc.message
    return render(request, "web/partials/price.html", context)


@page()
def quote_detail(request, pk):
    quote = get_object_or_404(quote_selectors.quotes_for(request.user), pk=pk)
    initial = {}
    if quote.previous_policy_id:
        initial["start_date"] = renewal_rules.renewal_start(
            quote.previous_policy.end_date, timezone.localdate()
        )
    form = forms.ProposalForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if request.user.role not in SELLERS:
            raise Http404
        proposal = policies.create_proposal(quote=quote, **form.cleaned_data)
        return redirect("web:proposal", proposal.pk)
    return render(
        request,
        "web/quote_detail.html",
        {"quote": quote, "form": form, "needs_kyc": quote.customer.kyc_status != KYCStatus.VERIFIED},
    )


def _can_simulate() -> bool:
    return settings.PAYMENTS_ALLOW_SIMULATION and isinstance(get_gateway(), MockGateway)


@page()
def proposal_detail(request, pk):
    proposal = get_object_or_404(policy_selectors.proposals_for(request.user), pk=pk)
    return render(request, "web/proposal.html", {"proposal": proposal, "can_simulate": _can_simulate()})


def _pay(request, payment):
    """Demo checkout on the mock gateway. A live site would open the Razorpay window here."""
    if not _can_simulate():
        raise Http404
    if request.user.pk != payment.customer_id and request.user.role != Role.ADMIN:
        raise DomainError("Only the paying customer can complete this payment.")
    payments.apply_capture(
        order_id=payment.gateway_order_id,
        gateway_payment_id=f"pay_web_{payment.pk}",
        amount=payment.amount,
    )


@require_POST
@page(*SELLERS)
def proposal_pay(request, pk):
    proposal = get_object_or_404(policy_selectors.proposals_for(request.user), pk=pk)
    _pay(request, policies.start_payment(proposal=proposal))
    proposal.refresh_from_db()
    if proposal.status != ProposalStatus.ISSUED:
        messages.error(request, "We could not issue the policy, so your money is being refunded.")
        return redirect("web:proposal", pk)
    messages.success(request, "Payment received. Your policy is ready!")
    return redirect("web:policy", proposal.policy.pk)


# ---------- policies ----------
@page()
def policy_list(request):
    queryset = policy_selectors.policies_for(request.user).order_by("-created_at")
    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(number__icontains=search)
            | Q(vehicle_registration__icontains=search)
            | Q(customer__full_name__icontains=search)
        )
    template = (
        "web/partials/policy_rows.html" if request.headers.get("HX-Request") else "web/policy_list.html"
    )
    return render(request, template, {"policies": queryset[:100], "q": search})


@page()
def policy_detail(request, pk):
    policy = get_object_or_404(policy_selectors.policies_for(request.user), pk=pk)
    version = policy.versions.get(version=policy.current_version)
    days_left = (policy.end_date - timezone.localdate()).days
    renewable = (
        policy.status in (PolicyStatus.ACTIVE, PolicyStatus.EXPIRED)
        and days_left <= renewal_rules.RENEWAL_WINDOW_DAYS
    )
    term = max((policy.end_date - policy.start_date).days, 1)
    used = (timezone.localdate() - policy.start_date).days
    offered = policy.product.addons.filter(is_active=True)
    covered = version.inputs.get("addons", [])
    return render(
        request,
        "web/policy.html",
        {
            "policy": policy,
            "version": version,
            "days_left": days_left,
            "term_percent": min(max(used * 100 // term, 0), 100),
            "renewable": renewable and request.user.role in SELLERS,
            "can_change": policy.status == PolicyStatus.ACTIVE and request.user.role in SELLERS,
            "can_claim": policy.status != PolicyStatus.CANCELLED and request.user.role != Role.UNDERWRITER,
            "addable": [a for a in offered if a.code not in covered],
            "removable": [a for a in offered if a.code in covered],
            "changes": endorsement_selectors.endorsements_for(request.user).filter(policy=policy),
            "claims": claim_selectors.claims_for(request.user).filter(policy=policy),
        },
    )


@page()
def policy_document(request, pk):
    policy = get_object_or_404(policy_selectors.policies_for(request.user), pk=pk)
    version = policy.versions.get(version=policy.current_version)
    if not version.document:
        raise DomainError("Your document is still being prepared. Try again in a moment.")
    return FileResponse(
        version.document.open("rb"), as_attachment=True, filename=f"{policy.number}-v{version.version}.pdf"
    )


@require_POST
@page(*SELLERS)
def policy_renew(request, pk):
    policy = get_object_or_404(policy_selectors.policies_for(request.user), pk=pk)
    return redirect("web:quote", renewals.create_renewal_quote(policy=policy).pk)


@require_POST
@page(*SELLERS)
def policy_change(request, pk):
    policy = get_object_or_404(policy_selectors.policies_for(request.user), pk=pk)
    kind, _, code = request.POST.get("change", "").partition(":")
    if kind not in ("ADD_ADDON", "REMOVE_ADDON") or not code:
        raise DomainError("Choose what you would like to change.")
    endorsements.request_endorsement(
        policy=policy,
        actor=request.user,
        endorsement_type=kind,
        changes={"addon": code},
        effective_date=timezone.localdate(),
    )
    messages.success(request, "Change requested. An underwriter will review it.")
    return redirect("web:policy", pk)


@require_POST
@page(*SELLERS)
def endorsement_pay(request, pk):
    endorsement = get_object_or_404(endorsement_selectors.endorsements_for(request.user), pk=pk)
    _pay(request, endorsements.start_payment(endorsement=endorsement))
    messages.success(request, "Payment received and your cover is updated.")
    return redirect("web:policy", endorsement.policy_id)


# ---------- claims ----------
@page()
def claim_list(request):
    queryset = claim_selectors.claims_for(request.user).order_by("-reported_at")
    status = request.GET.get("status", "")
    if status in ClaimStatus.values:
        queryset = queryset.filter(status=status)
    template = "web/partials/claim_rows.html" if request.headers.get("HX-Request") else "web/claim_list.html"
    return render(
        request, template, {"claims": queryset[:100], "status": status, "statuses": ClaimStatus.choices}
    )


@page(*ClaimViewSet.role_rules["create"])
def claim_new(request, policy_id):
    policy = get_object_or_404(policy_selectors.policies_for(request.user), pk=policy_id)
    form = forms.ClaimForm(request.POST or None, initial={"incident_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            claim = claims.register_claim(policy=policy, actor=request.user, **form.cleaned_data)
        except DomainError as exc:
            form.add_error(None, error_text(exc))
        else:
            messages.success(request, f"Claim {claim.number} registered. We will guide you from here.")
            return redirect("web:claim", claim.pk)
    return render(request, "web/claim_new.html", {"form": form, "policy": policy})


# action -> (service, form, keyword the form's data is passed as)
CLAIM_ACTIONS = {
    "request_documents": (claims.request_documents, None),
    "assign_surveyor": (claims.assign_surveyor, forms.AssignForm),
    "survey": (claims.submit_survey, forms.SurveyForm),
    "approve": (claims.approve_claim, forms.ApproveForm),
    "reject": (claims.reject_claim, forms.RejectForm),
    "settle": (claims.settle_claim, forms.SettleForm),
    "close": (claims.close_claim, None),
    "withdraw": (claims.withdraw_claim, None),
}
# which actions make sense in which state
AVAILABLE = {
    "FNOL": ["request_documents", "reject", "withdraw"],
    "DOCUMENTS_PENDING": ["assign_surveyor", "reject", "withdraw"],
    "SURVEY": ["assign_surveyor", "survey", "reject"],
    "ASSESSMENT": ["approve", "reject"],
    "APPROVED": ["settle"],
    "SETTLED": ["close"],
    "REJECTED": ["close"],
    "CLOSED": [],
}
NEXT_STEP = {
    "FNOL": "We have your report. A claims officer will ask for your documents.",
    "DOCUMENTS_PENDING": "Upload the documents listed below so we can send a surveyor.",
    "SURVEY": "A surveyor is checking the damage or treatment.",
    "ASSESSMENT": "We are working out the amount payable.",
    "APPROVED": "Approved. Your payment is being arranged.",
    "REJECTED": "This claim was not approved. See the reason below.",
    "SETTLED": "Paid. Thank you for your patience.",
    "CLOSED": "This claim is closed.",
}


ACTION_LABELS = {
    "request_documents": "Request documents",
    "assign_surveyor": "Assign surveyor",
    "survey": "Submit survey",
    "approve": "Approve claim",
    "reject": "Reject claim",
    "settle": "Record settlement",
    "close": "Close claim",
    "withdraw": "Withdraw claim",
}
# these cannot be undone, so the browser asks first
CONFIRM = {
    "reject": "Reject this claim? This cannot be undone.",
    "withdraw": "Withdraw this claim? This cannot be undone.",
}
STEPS = [
    ("FNOL", "Reported"),
    ("DOCUMENTS_PENDING", "Documents"),
    ("SURVEY", "Survey"),
    ("ASSESSMENT", "Assessment"),
    ("APPROVED", "Approved"),
    ("SETTLED", "Paid"),
]


def _steps(claim) -> list[dict]:
    reached = {"FNOL", *claim.events.values_list("to_status", flat=True)}

    def state(code):
        if code == claim.status:
            return "current"
        return "done" if code in reached else ""

    return [{"label": label, "state": state(code)} for code, label in STEPS]


def _allowed(user, name: str) -> bool:
    roles = ClaimViewSet.role_rules.get(name)
    return user.is_superuser or roles is None or user.role in roles


def _claim_context(request, claim, **extra):
    user = request.user
    present = {d.doc_type: d for d in claim.documents.all()}
    actions = [
        {
            "name": name,
            "label": ACTION_LABELS[name],
            "confirm": CONFIRM.get(name, ""),
            "form": CLAIM_ACTIONS[name][1]() if CLAIM_ACTIONS[name][1] else None,
        }
        for name in AVAILABLE[claim.status]
        if _allowed(user, name) and (name != "survey" or claim.surveyor_id == user.pk)
    ]
    can_review = user.role in (Role.CLAIMS_OFFICER, Role.UNDERWRITER, Role.ADMIN)
    return {
        "claim": claim,
        "next_step": NEXT_STEP[claim.status],
        "steps": _steps(claim),
        "documents": claim.documents.all(),
        "required": [
            {"type": kind, "done": kind in present} for kind in REQUIRED_DOCUMENTS[claim.policy.product.line]
        ],
        "upload_form": forms.UploadForm() if claim.status in claims.OPEN_FOR_UPLOAD else None,
        "can_verify": _allowed(user, "verify_document"),
        "actions": actions,
        "events": claim.events.select_related("actor"),
        "flags": claim.fraud_flags.all() if can_review else [],
        **extra,
    }


@page()
def claim_detail(request, pk):
    claim = get_object_or_404(claim_selectors.claims_for(request.user), pk=pk)
    return render(request, "web/claim.html", _claim_context(request, claim))


def _claim_panel(request, pk, work, success: str):
    """Run a claim operation and re-render the claim panel (HTMX) or redirect (no JavaScript)."""
    claim = get_object_or_404(claim_selectors.claims_for(request.user), pk=pk)
    notice, problem = success, ""
    try:
        work(claim)
    except (DomainError, ValidationError) as exc:
        notice, problem = "", error_text(exc)
    if not request.headers.get("HX-Request"):
        messages.add_message(request, messages.ERROR if problem else messages.SUCCESS, problem or notice)
        return redirect("web:claim", pk)
    claim = claim_selectors.claims_for(request.user).get(pk=pk)
    context = _claim_context(request, claim, notice=notice, problem=problem)
    return render(request, "web/partials/claim_body.html", context)


@require_POST
@page()
def claim_action(request, pk, name):
    if name not in CLAIM_ACTIONS:
        raise Http404
    if not _allowed(request.user, name):
        return _claim_panel(request, pk, _deny, "")
    service, form_class = CLAIM_ACTIONS[name]

    def work(claim):
        values = {}
        if form_class:
            form = form_class(request.POST)
            if not form.is_valid():
                raise ValidationError([f"{k}: {' '.join(v)}" for k, v in form.errors.items()])
            values = form.cleaned_data
        service(claim=claim, actor=request.user, **values)

    return _claim_panel(request, pk, work, "Claim updated.")


def _deny(_claim):
    raise DomainError("Your role cannot do that.")


@require_POST
@page()
def claim_upload(request, pk):
    def work(claim):
        form = forms.UploadForm(request.POST, request.FILES)
        if not form.is_valid():
            raise ValidationError("Choose a document type and a file.")
        claims.add_document(
            claim=claim,
            actor=request.user,
            doc_type=form.cleaned_data["doc_type"],
            upload=form.cleaned_data["file"],
        )

    return _claim_panel(request, pk, work, "Document uploaded.")


@require_POST
@page(*ClaimViewSet.role_rules["verify_document"])
def claim_verify(request, pk, document_id):
    def work(claim):
        claims.verify_document(
            document=get_object_or_404(claim.documents, pk=document_id), actor=request.user
        )

    return _claim_panel(request, pk, work, "Document verified.")


@page()
def claim_document(request, pk, document_id):
    claim = get_object_or_404(claim_selectors.claims_for(request.user), pk=pk)
    document = get_object_or_404(claim.documents, pk=document_id)
    return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.original_name)


# ---------- approvals ----------
APPROVERS = (Role.UNDERWRITER, Role.ADMIN)


@page(*APPROVERS, Role.CLAIMS_OFFICER)
def approvals(request):
    underwriting = request.user.role in APPROVERS or request.user.is_superuser
    context = {
        "flags": FraudFlag.objects.filter(status="OPEN").select_related("claim"),
        "underwriting": underwriting,
    }
    if underwriting:
        context |= {
            "kyc_waiting": User.objects.filter(kyc_status=KYCStatus.SUBMITTED),
            "proposals": policy_selectors.proposals_for(request.user).filter(
                status=ProposalStatus.UNDERWRITING_REVIEW
            ),
            "changes": endorsement_selectors.endorsements_for(request.user).filter(status="PENDING_APPROVAL"),
        }
    return render(request, "web/approvals.html", context)


@require_POST
@page(*APPROVERS, Role.CLAIMS_OFFICER)
def approval_decide(request, kind, pk):
    """HTMX: decide one queue item; an empty reply removes its row."""
    decision = request.POST.get("decision")
    if decision not in ("approve", "reject"):
        raise Http404
    approve = decision == "approve"
    underwriting = request.user.role in APPROVERS or request.user.is_superuser
    try:
        if kind == "flag":
            fraud.review_flag(
                flag=get_object_or_404(FraudFlag, pk=pk),
                reviewer=request.user,
                status="CLEARED" if approve else "CONFIRMED",
                note="Reviewed on the web",
            )
        elif not underwriting:
            raise DomainError("Your role cannot do that.")
        elif kind == "kyc":
            accounts.review_kyc(get_object_or_404(User, pk=pk), approve=approve)
        elif kind == "proposal":
            proposal = get_object_or_404(policy_selectors.proposals_for(request.user), pk=pk)
            policies.review_proposal(proposal=proposal, reviewer=request.user, approve=approve)
        elif kind == "change":
            item = get_object_or_404(endorsement_selectors.endorsements_for(request.user), pk=pk)
            endorsements.review_endorsement(endorsement=item, reviewer=request.user, approve=approve)
        else:
            raise Http404
    except DomainError as exc:
        return render(request, "web/partials/decided.html", {"problem": error_text(exc)})
    return render(request, "web/partials/decided.html", {"approved": approve})


@page()
def payment_list(request):
    return render(
        request, "web/payments.html", {"payments": payment_selectors.payments_for(request.user)[:100]}
    )
