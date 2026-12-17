from rest_framework.routers import SimpleRouter

from .views import ClaimViewSet

router = SimpleRouter(trailing_slash=False)
router.register("claims", ClaimViewSet, basename="claim")

urlpatterns = router.urls
