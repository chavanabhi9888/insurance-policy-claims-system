from django.urls import path

from . import views

urlpatterns = [
    path("endorsements", views.EndorsementListCreateView.as_view(), name="endorsements"),
    path("endorsements/<int:pk>", views.EndorsementDetailView.as_view(), name="endorsement-detail"),
    path("endorsements/<int:pk>/approve", views.EndorsementApproveView.as_view(), name="endorsement-approve"),
    path("endorsements/<int:pk>/reject", views.EndorsementRejectView.as_view(), name="endorsement-reject"),
    path("endorsements/<int:pk>/pay", views.EndorsementPayView.as_view(), name="endorsement-pay"),
]
