from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.common.permissions import has_role

from . import selectors


class PeriodSerializer(serializers.Serializer):
    from_date = serializers.DateField(required=False)
    to_date = serializers.DateField(required=False)

    def validate(self, attrs):
        attrs.setdefault("to_date", timezone.localdate())
        attrs.setdefault("from_date", attrs["to_date"] - timedelta(days=365))
        if attrs["from_date"] > attrs["to_date"]:
            raise serializers.ValidationError({"from_date": "Must not be after to_date."})
        return attrs


def stringify_money(value):
    if isinstance(value, dict):
        return {k: stringify_money(v) for k, v in value.items()}
    if isinstance(value, list):
        return [stringify_money(v) for v in value]
    return f"{value:.2f}" if isinstance(value, Decimal) else value


class ReportView(APIView):
    permission_classes = [has_role(Role.ADMIN, Role.UNDERWRITER)]
    report = None

    @extend_schema(parameters=[PeriodSerializer], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        period = PeriodSerializer(data=request.query_params)
        period.is_valid(raise_exception=True)
        build = getattr(selectors, self.report)
        data = build(period.validated_data["from_date"], period.validated_data["to_date"])
        return Response(stringify_money(data))
