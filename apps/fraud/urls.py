from django.urls import path

from . import views

urlpatterns = [
    path("fraud/flags", views.FlagListView.as_view(), name="fraud-flags"),
    path("fraud/flags/<int:pk>/review", views.FlagReviewView.as_view(), name="fraud-flag-review"),
]
