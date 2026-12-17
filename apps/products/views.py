from rest_framework import generics, status
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import has_role

from . import selectors, services
from .models import RateTable
from .serializers import ProductSerializer, RateTableSerializer


class ProductListView(generics.ListAPIView):
    serializer_class = ProductSerializer
    filterset_fields = ["line"]

    def get_queryset(self):
        return selectors.active_products()


class ProductDetailView(generics.RetrieveAPIView):
    serializer_class = ProductSerializer
    lookup_field = "code"

    def get_queryset(self):
        return selectors.active_products()


class RateTableListCreateView(generics.ListCreateAPIView):
    permission_classes = [has_role(Role.ADMIN, Role.UNDERWRITER)]
    serializer_class = RateTableSerializer
    queryset = RateTable.objects.select_related("product").prefetch_related("rules")
    filterset_fields = ["product__code", "is_active"]

    def get_permissions(self):
        if self.request.method == "POST":
            return [has_role(Role.ADMIN)()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        table = services.publish_rate_table(**data.validated_data)
        return Response(self.get_serializer(table).data, status=status.HTTP_201_CREATED)


class RateTableDetailView(generics.RetrieveAPIView):
    permission_classes = [has_role(Role.ADMIN, Role.UNDERWRITER)]
    serializer_class = RateTableSerializer
    queryset = RateTable.objects.select_related("product").prefetch_related("rules")
