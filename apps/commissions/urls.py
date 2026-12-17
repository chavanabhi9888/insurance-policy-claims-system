from django.urls import path

from . import views

urlpatterns = [
    path("commissions/rules", views.RuleListCreateView.as_view(), name="commission-rules"),
    path("commissions/entries", views.EntryListView.as_view(), name="commission-entries"),
    path("commissions/statements", views.StatementListView.as_view(), name="statements"),
    path("commissions/statements/generate", views.StatementGenerateView.as_view(), name="statement-generate"),
    path("commissions/statements/<int:pk>/pay", views.StatementPayView.as_view(), name="statement-pay"),
]
