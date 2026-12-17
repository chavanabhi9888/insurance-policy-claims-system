from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel

USER = settings.AUTH_USER_MODEL


class BusinessType(models.TextChoices):
    NEW = "NEW", "New business"
    RENEWAL = "RENEWAL", "Renewal"


class CommissionRule(TimeStampedModel):
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, related_name="commission_rules")
    business_type = models.CharField(max_length=10, choices=BusinessType.choices)
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2)
    effective_from = models.DateField()

    class Meta:
        ordering = ["product_id", "business_type", "-effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "business_type", "effective_from"], name="commission_rule_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(rate_percent__gte=0, rate_percent__lte=100), name="commission_rate_range"
            ),
        ]

    def __str__(self):
        return f"{self.product_id} {self.business_type} {self.rate_percent}%"


class StatementStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PAID = "PAID", "Paid"


class PayoutStatement(TimeStampedModel):
    agent = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="payout_statements")
    period = models.DateField(help_text="First day of the month")
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2)
    tds_amount = models.DecimalField(max_digits=12, decimal_places=2)
    net_amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=6, choices=StatementStatus.choices, default=StatementStatus.DRAFT)
    payment_reference = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-period", "agent_id"]
        constraints = [models.UniqueConstraint(fields=["agent", "period"], name="statement_per_agent_month")]

    def __str__(self):
        return f"{self.agent_id} {self.period:%Y-%m}"


class CommissionEntry(TimeStampedModel):
    agent = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="commission_entries")
    policy = models.ForeignKey("policies.Policy", on_delete=models.PROTECT, related_name="commission_entries")
    ledger = models.OneToOneField(
        "policies.PremiumLedger", on_delete=models.PROTECT, related_name="commission"
    )
    base_amount = models.DecimalField(max_digits=12, decimal_places=2)
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)  # negative claws back
    earned_on = models.DateField()
    statement = models.ForeignKey(
        PayoutStatement, on_delete=models.PROTECT, null=True, blank=True, related_name="entries"
    )

    class Meta(TimeStampedModel.Meta):
        indexes = [models.Index(fields=["agent", "earned_on"]), models.Index(fields=["statement"])]

    def __str__(self):
        return f"{self.agent_id} {self.amount}"
