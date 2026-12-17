from django.urls import path

from . import views

urlpatterns = [
    path("quotes", views.QuoteListCreateView.as_view(), name="quotes"),
    path("quotes/<int:pk>", views.QuoteDetailView.as_view(), name="quote-detail"),
]
