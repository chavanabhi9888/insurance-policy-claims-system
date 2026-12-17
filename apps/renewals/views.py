from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import has_role
from apps.policies.models import PolicyStatus
from apps.policies.selectors import policies_for
from apps.policies.serializers import PolicySerializer
from apps.quotes.serializers import QuoteSerializer

from . import rules, services


class RenewalDueListView(generics.ListAPIView):
    serializer_class = PolicySerializer

    def get_queryset(self):
        horizon = timezone.localdate() + timedelta(days=rules.RENEWAL_WINDOW_DAYS)
        return (
            policies_for(self.request.user)
            .filter(status__in=[PolicyStatus.ACTIVE, PolicyStatus.EXPIRED], end_date__lte=horizon)
            .order_by("end_date", "id")
        )


class RenewalQuoteView(generics.GenericAPIView):
    permission_classes = [has_role(Role.CUSTOMER, Role.AGENT, Role.ADMIN)]
    serializer_class = QuoteSerializer

    @extend_schema(request=None, responses={201: QuoteSerializer})
    def post(self, request, policy_id):
        policy = get_object_or_404(policies_for(request.user), pk=policy_id)
        quote = services.create_renewal_quote(policy=policy)
        return Response(QuoteSerializer(quote).data, status=status.HTTP_201_CREATED)
