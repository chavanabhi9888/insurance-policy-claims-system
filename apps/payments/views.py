import uuid

from django.conf import settings
from django.http import Http404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.common.exceptions import DomainError, ForbiddenError

from . import selectors, services, webhooks
from .gateway import MockGateway, get_gateway, verify_signature
from .serializers import PaymentSerializer, RefundSerializer


class PaymentListView(generics.ListAPIView):
    serializer_class = PaymentSerializer
    filterset_fields = ["status", "purpose"]

    def get_queryset(self):
        return selectors.payments_for(self.request.user)


class PaymentDetailView(generics.RetrieveAPIView):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        return selectors.payments_for(self.request.user)


class RefundListView(generics.ListAPIView):
    serializer_class = RefundSerializer
    filterset_fields = ["status"]

    def get_queryset(self):
        return selectors.refunds_for(self.request.user)


class RazorpayWebhookView(APIView):
    """Authenticated by HMAC signature over the raw body, not by JWT."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes: list = []

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        body = request.body
        signature = request.headers.get("X-Razorpay-Signature", "")
        if not verify_signature(body, signature, settings.RAZORPAY_WEBHOOK_SECRET):
            raise DomainError("Invalid webhook signature.", code="invalid_signature")
        outcome = webhooks.handle_webhook(body, request.headers.get("X-Razorpay-Event-Id"))
        return Response({"outcome": outcome})


class SimulateCaptureView(generics.GenericAPIView):
    """Local demo only: stands in for the customer completing checkout on the mock gateway."""

    serializer_class = PaymentSerializer

    def get_queryset(self):
        return selectors.payments_for(self.request.user)

    @extend_schema(request=None)
    def post(self, request, pk):
        if not (settings.PAYMENTS_ALLOW_SIMULATION and isinstance(get_gateway(), MockGateway)):
            raise Http404
        payment = self.get_object()
        if request.user.pk != payment.customer_id and request.user.role != Role.ADMIN:
            raise ForbiddenError("Only the paying customer can complete this payment.")
        payment = services.apply_capture(
            order_id=payment.gateway_order_id,
            gateway_payment_id=payment.gateway_payment_id or f"pay_mock_{uuid.uuid4().hex[:16]}",
            amount=payment.amount,
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=payment.pk)).data)
