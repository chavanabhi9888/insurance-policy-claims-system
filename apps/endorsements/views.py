from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import has_role, read_only_or_role
from apps.payments.serializers import CheckoutSerializer
from apps.policies.selectors import policies_for

from . import selectors, services
from .serializers import EndorsementCreateSerializer, EndorsementReviewSerializer, EndorsementSerializer

REQUESTERS = (Role.CUSTOMER, Role.AGENT, Role.ADMIN)


class EndorsementListCreateView(generics.ListAPIView):
    permission_classes = [read_only_or_role(*REQUESTERS)]
    serializer_class = EndorsementSerializer
    filterset_fields = ["status", "policy"]

    def get_queryset(self):
        return selectors.endorsements_for(self.request.user)

    @extend_schema(request=EndorsementCreateSerializer, responses={201: EndorsementSerializer})
    def post(self, request):
        data = EndorsementCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        policy = get_object_or_404(policies_for(request.user), pk=values.pop("policy_id"))
        endorsement = services.request_endorsement(policy=policy, actor=request.user, **values)
        return Response(EndorsementSerializer(endorsement).data, status=status.HTTP_201_CREATED)


class EndorsementDetailView(generics.RetrieveAPIView):
    serializer_class = EndorsementSerializer

    def get_queryset(self):
        return selectors.endorsements_for(self.request.user)


class _ReviewView(generics.GenericAPIView):
    permission_classes = [has_role(Role.UNDERWRITER, Role.ADMIN)]
    serializer_class = EndorsementReviewSerializer
    approve: bool

    def get_queryset(self):
        return selectors.endorsements_for(self.request.user)

    @extend_schema(responses=EndorsementSerializer)
    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        endorsement = services.review_endorsement(
            endorsement=self.get_object(), reviewer=request.user, approve=self.approve, **data.validated_data
        )
        return Response(EndorsementSerializer(endorsement).data)


class EndorsementApproveView(_ReviewView):
    approve = True


class EndorsementRejectView(_ReviewView):
    approve = False


class EndorsementPayView(generics.GenericAPIView):
    permission_classes = [has_role(*REQUESTERS)]
    serializer_class = CheckoutSerializer

    def get_queryset(self):
        return selectors.endorsements_for(self.request.user)

    @extend_schema(request=None, responses={201: CheckoutSerializer})
    def post(self, request, pk):
        payment = services.start_payment(endorsement=self.get_object())
        return Response(CheckoutSerializer(payment).data, status=status.HTTP_201_CREATED)
