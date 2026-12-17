from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.exceptions import DomainError
from apps.common.permissions import has_role, read_only_or_role
from apps.payments.serializers import CheckoutSerializer
from apps.quotes.selectors import quotes_for

from . import selectors, services
from .serializers import (
    PolicySerializer,
    PolicyVersionSerializer,
    ProposalCreateSerializer,
    ProposalReviewSerializer,
    ProposalSerializer,
)

SELLERS = (Role.CUSTOMER, Role.AGENT, Role.ADMIN)


class ProposalListCreateView(generics.ListAPIView):
    permission_classes = [read_only_or_role(*SELLERS)]
    serializer_class = ProposalSerializer
    filterset_fields = ["status"]

    def get_queryset(self):
        return selectors.proposals_for(self.request.user)

    @extend_schema(request=ProposalCreateSerializer, responses={201: ProposalSerializer})
    def post(self, request):
        data = ProposalCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        quote = get_object_or_404(quotes_for(request.user), pk=values.pop("quote_id"))
        proposal = services.create_proposal(quote=quote, **values)
        return Response(ProposalSerializer(proposal).data, status=status.HTTP_201_CREATED)


class ProposalDetailView(generics.RetrieveAPIView):
    serializer_class = ProposalSerializer

    def get_queryset(self):
        return selectors.proposals_for(self.request.user)


class ProposalReviewView(generics.GenericAPIView):
    permission_classes = [has_role(Role.UNDERWRITER, Role.ADMIN)]
    serializer_class = ProposalReviewSerializer

    def get_queryset(self):
        return selectors.proposals_for(self.request.user)

    @extend_schema(responses=ProposalSerializer)
    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        proposal = services.review_proposal(
            proposal=self.get_object(), reviewer=request.user, **data.validated_data
        )
        return Response(ProposalSerializer(proposal).data)


class ProposalPayView(generics.GenericAPIView):
    permission_classes = [has_role(*SELLERS)]
    serializer_class = CheckoutSerializer

    def get_queryset(self):
        return selectors.proposals_for(self.request.user)

    @extend_schema(request=None, responses={201: CheckoutSerializer})
    def post(self, request, pk):
        payment = services.start_payment(proposal=self.get_object())
        return Response(CheckoutSerializer(payment).data, status=status.HTTP_201_CREATED)


class PolicyListView(generics.ListAPIView):
    serializer_class = PolicySerializer
    filterset_fields = {"status": ["exact"], "product__code": ["exact"], "end_date": ["gte", "lte"]}
    ordering_fields = ["start_date", "end_date", "created_at"]

    def get_queryset(self):
        return selectors.policies_for(self.request.user)


class PolicyDetailView(generics.RetrieveAPIView):
    serializer_class = PolicySerializer

    def get_queryset(self):
        return selectors.policies_for(self.request.user)


class PolicyVersionListView(generics.ListAPIView):
    serializer_class = PolicyVersionSerializer
    filter_backends: list = []

    def get_queryset(self):
        policy = get_object_or_404(selectors.policies_for(self.request.user), pk=self.kwargs.get("pk"))
        return policy.versions.all()


class PolicyDocumentView(generics.GenericAPIView):
    serializer_class = PolicySerializer

    def get_queryset(self):
        return selectors.policies_for(self.request.user)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        policy = self.get_object()
        version = policy.versions.get(version=policy.current_version)
        if not version.document:
            raise DomainError("The document is still being generated.", code="document_not_ready")
        return FileResponse(
            version.document.open("rb"),
            as_attachment=True,
            filename=f"{policy.number}-v{version.version}.pdf",
            content_type="application/pdf",
        )
