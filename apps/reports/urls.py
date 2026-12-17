from django.urls import path

from .views import ReportView

REPORTS = {
    "gwp": "gwp",
    "loss-ratio": "loss_ratio",
    "claims-tat": "claims_tat",
    "renewal-ratio": "renewal_ratio",
    "dashboard": "dashboard",
}

urlpatterns = [
    path(f"reports/{slug}", ReportView.as_view(report=name), name=f"report-{slug}")
    for slug, name in REPORTS.items()
]
