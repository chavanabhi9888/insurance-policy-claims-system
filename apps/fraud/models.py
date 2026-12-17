from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from apps.common.models import TimeStampedModel


class Severity(models.TextChoices):
    MEDIUM = "MEDIUM", "Medium"
    HIGH = "HIGH", "High"


class FlagStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CLEARED = "CLEARED", "Cleared"
    CONFIRMED = "CONFIRMED", "Confirmed"


class FraudFlag(TimeStampedModel):
    claim = models.ForeignKey("claims.Claim", on_delete=models.CASCADE, related_name="fraud_flags")
    rule_code = models.CharField(max_length=30)
    severity = models.CharField(max_length=6, choices=Severity.choices)
    detail = models.CharField(max_length=255)
    status = models.CharField(max_length=10, choices=FlagStatus.choices, default=FlagStatus.OPEN)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    review_note = models.CharField(max_length=255, blank=True)
    history = HistoricalRecords()

    class Meta(TimeStampedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["claim", "rule_code"], name="fraud_flag_once")]
        indexes = [models.Index(fields=["status", "severity"])]

    def __str__(self):
        return f"{self.claim_id}:{self.rule_code}"
