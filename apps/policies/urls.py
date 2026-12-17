from django.urls import path

from . import views

urlpatterns = [
    path("proposals", views.ProposalListCreateView.as_view(), name="proposals"),
    path("proposals/<int:pk>", views.ProposalDetailView.as_view(), name="proposal-detail"),
    path("proposals/<int:pk>/review", views.ProposalReviewView.as_view(), name="proposal-review"),
    path("proposals/<int:pk>/pay", views.ProposalPayView.as_view(), name="proposal-pay"),
    path("policies", views.PolicyListView.as_view(), name="policies"),
    path("policies/<int:pk>", views.PolicyDetailView.as_view(), name="policy-detail"),
    path("policies/<int:pk>/versions", views.PolicyVersionListView.as_view(), name="policy-versions"),
    path("policies/<int:pk>/document", views.PolicyDocumentView.as_view(), name="policy-document"),
]
