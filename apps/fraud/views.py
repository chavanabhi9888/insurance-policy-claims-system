from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import has_role

from . import services
from .models import FraudFlag

REVIEWERS = (Role.CLAIMS_OFFICER, Role.UNDERWRITER, Role.ADMIN)


class FlagSerializer(serializers.ModelSerializer):
    claim_number = serializers.CharField(source="claim.number")

    class Meta:
        model = FraudFlag
        fields = ["id", "claim", "claim_number", "rule_code", "severity", "detail", "status", "review_note"]


class FlagReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["CLEARED", "CONFIRMED"])
    note = serializers.CharField(max_length=255)


class FlagListView(generics.ListAPIView):
    permission_classes = [has_role(*REVIEWERS)]
    serializer_class = FlagSerializer
    filterset_fields = ["status", "severity", "claim", "rule_code"]
    queryset = FraudFlag.objects.select_related("claim")


class FlagReviewView(generics.GenericAPIView):
    permission_classes = [has_role(*REVIEWERS)]
    serializer_class = FlagReviewSerializer

    @extend_schema(responses=FlagSerializer)
    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        flag = services.review_flag(
            flag=get_object_or_404(FraudFlag, pk=pk), reviewer=request.user, **data.validated_data
        )
        return Response(FlagSerializer(flag).data)
