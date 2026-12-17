from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.common.models import TimeStampedModel


class QuoteStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CONVERTED = "CONVERTED", "Converted to proposal"


class Quote(TimeStampedModel):
    number = models.CharField(max_length=24, unique=True)
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, related_name="quotes")
    rate_table = models.ForeignKey("products.RateTable", on_delete=models.PROTECT, related_name="quotes")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="quotes")
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="sold_quotes"
    )
    previous_policy = models.ForeignKey(
        "policies.Policy", on_delete=models.PROTECT, null=True, blank=True, related_name="renewal_quotes"
    )
    status = models.CharField(max_length=10, choices=QuoteStatus.choices, default=QuoteStatus.OPEN)
    inputs = models.JSONField()
    breakdown = models.JSONField()
    sum_insured = models.DecimalField(max_digits=14, decimal_places=2)
    net_premium = models.DecimalField(max_digits=12, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2)
    total_premium = models.DecimalField(max_digits=12, decimal_places=2)
    rated_on = models.DateField()
    valid_until = models.DateField()

    class Meta(TimeStampedModel.Meta):
        indexes = [models.Index(fields=["customer", "status"]), models.Index(fields=["created_at"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(total_premium__gt=0), name="quote_premium_positive"),
        ]

    def __str__(self):
        return self.number

    @property
    def is_expired(self) -> bool:
        return self.status == QuoteStatus.OPEN and self.valid_until < timezone.localdate()
