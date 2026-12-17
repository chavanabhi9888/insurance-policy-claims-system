from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import read_only_or_role

from . import selectors, services
from .serializers import QuoteCreateSerializer, QuoteSerializer


class QuoteListCreateView(generics.ListAPIView):
    permission_classes = [read_only_or_role(Role.CUSTOMER, Role.AGENT, Role.ADMIN)]
    serializer_class = QuoteSerializer
    filterset_fields = ["status", "product__code"]
    ordering_fields = ["created_at", "total_premium"]

    def get_queryset(self):
        return selectors.quotes_for(self.request.user)

    @extend_schema(request=QuoteCreateSerializer, responses={201: QuoteSerializer})
    def post(self, request):
        data = QuoteCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        customer, agent = services.resolve_customer(request.user, data.validated_data.get("customer_email"))
        quote = services.create_quote(
            product=data.validated_data["product"],
            customer=customer,
            agent=agent,
            inputs=data.validated_data["inputs"],
        )
        return Response(QuoteSerializer(quote).data, status=status.HTTP_201_CREATED)


class QuoteDetailView(generics.RetrieveAPIView):
    serializer_class = QuoteSerializer

    def get_queryset(self):
        return selectors.quotes_for(self.request.user)
