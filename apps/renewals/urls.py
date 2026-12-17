from django.urls import path

from . import views

urlpatterns = [
    path("renewals/due", views.RenewalDueListView.as_view(), name="renewals-due"),
    path("renewals/<int:policy_id>/quote", views.RenewalQuoteView.as_view(), name="renewal-quote"),
]
