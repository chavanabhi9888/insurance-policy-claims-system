from django.urls import path

from . import views as v

app_name = "web"

urlpatterns = [
    path("", v.landing, name="landing"),
    path("login/", v.login_view, name="login"),
    path("register/", v.register_view, name="register"),
    path("logout/", v.logout_view, name="logout"),
    path("app/", v.home, name="home"),
    path("app/kyc/", v.kyc, name="kyc"),
    path("app/quote/<str:kind>/", v.quote_new, name="quote-new"),
    path("app/quote/<str:kind>/preview/", v.quote_preview, name="quote-preview"),
    path("app/quotes/<int:pk>/", v.quote_detail, name="quote"),
    path("app/proposals/<int:pk>/", v.proposal_detail, name="proposal"),
    path("app/proposals/<int:pk>/pay/", v.proposal_pay, name="proposal-pay"),
    path("app/policies/", v.policy_list, name="policies"),
    path("app/policies/<int:pk>/", v.policy_detail, name="policy"),
    path("app/policies/<int:pk>/document/", v.policy_document, name="policy-document"),
    path("app/policies/<int:pk>/renew/", v.policy_renew, name="policy-renew"),
    path("app/policies/<int:pk>/change/", v.policy_change, name="policy-change"),
    path("app/policies/<int:policy_id>/claim/", v.claim_new, name="claim-new"),
    path("app/changes/<int:pk>/pay/", v.endorsement_pay, name="endorsement-pay"),
    path("app/claims/", v.claim_list, name="claims"),
    path("app/claims/<int:pk>/", v.claim_detail, name="claim"),
    path("app/claims/<int:pk>/upload/", v.claim_upload, name="claim-upload"),
    path("app/claims/<int:pk>/do/<str:name>/", v.claim_action, name="claim-action"),
    path("app/claims/<int:pk>/documents/<int:document_id>/", v.claim_document, name="claim-document"),
    path("app/claims/<int:pk>/documents/<int:document_id>/verify/", v.claim_verify, name="claim-verify"),
    path("app/approvals/", v.approvals, name="approvals"),
    path("app/approvals/<str:kind>/<int:pk>/", v.approval_decide, name="approval-decide"),
    path("app/payments/", v.payment_list, name="payments"),
]
