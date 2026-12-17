from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.common.health import liveness, readiness

api_v1 = [
    path("", include("apps.accounts.urls")),
    path("", include("apps.products.urls")),
    path("", include("apps.quotes.urls")),
    path("", include("apps.policies.urls")),
    path("", include("apps.payments.urls")),
    path("", include("apps.notifications.urls")),
    path("", include("apps.claims.urls")),
    path("", include("apps.endorsements.urls")),
    path("", include("apps.renewals.urls")),
    path("", include("apps.commissions.urls")),
    path("", include("apps.fraud.urls")),
    path("", include("apps.reports.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", readiness, name="health"),
    path("health/live/", liveness, name="health-live"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/v1/", include(api_v1)),
    path("", include("apps.web.urls")),
]
