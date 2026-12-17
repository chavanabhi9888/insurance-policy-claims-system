from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import has_role
from apps.products.models import Product

from . import services
from .models import CommissionEntry, CommissionRule, PayoutStatement


class RuleSerializer(serializers.ModelSerializer):
    product = serializers.SlugRelatedField(slug_field="code", queryset=Product.objects.all())

    class Meta:
        model = CommissionRule
        fields = ["id", "product", "business_type", "rate_percent", "effective_from"]


class EntrySerializer(serializers.ModelSerializer):
    policy_number = serializers.CharField(source="policy.number")

    class Meta:
        model = CommissionEntry
        fields = [
            "id",
            "agent",
            "policy_number",
            "base_amount",
            "rate_percent",
            "amount",
            "earned_on",
            "statement",
        ]


class StatementSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayoutStatement
        fields = [
            "id",
            "agent",
            "period",
            "gross_amount",
            "tds_amount",
            "net_amount",
            "status",
            "payment_reference",
        ]


class GenerateSerializer(serializers.Serializer):
    period = serializers.DateField()


class PaySerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=64)


def _own_unless_admin(queryset, user):
    if not user.is_authenticated:  # schema generation
        return queryset.none()
    if user.role == Role.ADMIN or user.is_superuser:
        return queryset
    return queryset.filter(agent_id=user.pk)


class RuleListCreateView(generics.ListCreateAPIView):
    permission_classes = [has_role(Role.ADMIN)]
    serializer_class = RuleSerializer
    queryset = CommissionRule.objects.select_related("product")


class EntryListView(generics.ListAPIView):
    permission_classes = [has_role(Role.AGENT, Role.ADMIN)]
    serializer_class = EntrySerializer
    filterset_fields = ["statement", "earned_on"]

    def get_queryset(self):
        return _own_unless_admin(CommissionEntry.objects.select_related("policy"), self.request.user)


class StatementListView(generics.ListAPIView):
    permission_classes = [has_role(Role.AGENT, Role.ADMIN)]
    serializer_class = StatementSerializer
    filterset_fields = ["status", "period"]

    def get_queryset(self):
        return _own_unless_admin(PayoutStatement.objects.all(), self.request.user)


class StatementGenerateView(generics.GenericAPIView):
    permission_classes = [has_role(Role.ADMIN)]
    serializer_class = GenerateSerializer
    queryset = PayoutStatement.objects.none()

    @extend_schema(responses={201: StatementSerializer(many=True)})
    def post(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        created = services.generate_statements(data.validated_data["period"])
        return Response(StatementSerializer(created, many=True).data, status=status.HTTP_201_CREATED)


class StatementPayView(generics.GenericAPIView):
    permission_classes = [has_role(Role.ADMIN)]
    serializer_class = PaySerializer
    queryset = PayoutStatement.objects.none()

    @extend_schema(responses=StatementSerializer)
    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        statement = services.mark_paid(
            statement=get_object_or_404(PayoutStatement, pk=pk), **data.validated_data
        )
        return Response(StatementSerializer(statement).data)
