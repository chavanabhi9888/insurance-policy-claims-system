from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class PaymentPurpose(models.TextChoices):
    PROPOSAL = "PROPOSAL", "New or renewal policy"
    ENDORSEMENT = "ENDORSEMENT", "Endorsement additional premium"


class PaymentStatus(models.TextChoices):
    CREATED = "CREATED", "Order created"
    CAPTURED = "CAPTURED", "Captured"
    FAILED = "FAILED", "Failed"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED", "Partially refunded"
    REFUNDED = "REFUNDED", "Refunded"


class Payment(TimeStampedModel):
    purpose = models.CharField(max_length=12, choices=PaymentPurpose.choices)
    reference_id = models.PositiveBigIntegerField()  # proposal or endorsement id, per purpose
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.CREATED)
    gateway_order_id = models.CharField(max_length=64, unique=True)
    gateway_payment_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    captured_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["purpose", "reference_id"]),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="payment_amount_positive"),
            models.UniqueConstraint(
                fields=["purpose", "reference_id"],
                condition=models.Q(status="CREATED"),
                name="payment_one_open_order_per_reference",
            ),
        ]

    def __str__(self):
        return self.gateway_order_id


class RefundStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    PROCESSED = "PROCESSED", "Processed"


class Refund(TimeStampedModel):
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=RefundStatus.choices, default=RefundStatus.PENDING)
    idempotency_key = models.CharField(max_length=80, unique=True)
    gateway_refund_id = models.CharField(max_length=64, null=True, blank=True, unique=True)

    class Meta(TimeStampedModel.Meta):
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="refund_amount_positive")
        ]

    def __str__(self):
        return self.idempotency_key


class WebhookEvent(models.Model):
    """Processed gateway events; the unique id is what makes webhook handling idempotent."""

    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=60)
    outcome = models.CharField(max_length=30)
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.event_type}:{self.event_id}"
