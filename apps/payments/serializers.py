from django.conf import settings
from rest_framework import serializers

from .models import Payment, Refund


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ["id", "payment", "amount", "reason", "status", "created_at"]


class PaymentSerializer(serializers.ModelSerializer):
    refunds = RefundSerializer(many=True, read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "purpose",
            "reference_id",
            "amount",
            "currency",
            "status",
            "gateway_order_id",
            "captured_at",
            "refunds",
            "created_at",
        ]


class CheckoutSerializer(PaymentSerializer):
    """What a frontend needs to open the gateway checkout."""

    gateway_key_id = serializers.SerializerMethodField()

    class Meta(PaymentSerializer.Meta):
        fields = [*PaymentSerializer.Meta.fields, "gateway_key_id"]

    def get_gateway_key_id(self, _payment) -> str:
        return settings.RAZORPAY_KEY_ID or "mock"
