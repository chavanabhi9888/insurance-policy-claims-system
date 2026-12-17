from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from apps.common.models import TimeStampedModel

USER = settings.AUTH_USER_MODEL


class EndorsementType(models.TextChoices):
    ADD_ADDON = "ADD_ADDON", "Add add-on"
    REMOVE_ADDON = "REMOVE_ADDON", "Remove add-on"
    CHANGE_SUM_INSURED = "CHANGE_SUM_INSURED", "Change IDV / sum insured"
    CHANGE_CITY = "CHANGE_CITY", "Change city"
    ADD_MEMBER = "ADD_MEMBER", "Add member"
    REMOVE_MEMBER = "REMOVE_MEMBER", "Remove member"


class EndorsementStatus(models.TextChoices):
    PENDING_APPROVAL = "PENDING_APPROVAL", "Pending underwriter approval"
    PAYMENT_PENDING = "PAYMENT_PENDING", "Awaiting additional premium"
    APPLIED = "APPLIED", "Applied"
    REJECTED = "REJECTED", "Rejected"


OPEN_STATUSES = [EndorsementStatus.PENDING_APPROVAL, EndorsementStatus.PAYMENT_PENDING]


class Endorsement(TimeStampedModel):
    number = models.CharField(max_length=24, unique=True)
    policy = models.ForeignKey("policies.Policy", on_delete=models.PROTECT, related_name="endorsements")
    base_version = models.PositiveIntegerField()  # policy version the quote was calculated against
    endorsement_type = models.CharField(max_length=20, choices=EndorsementType.choices)
    changes = models.JSONField()
    effective_date = models.DateField()
    new_inputs = models.JSONField()
    new_breakdown = models.JSONField()
    premium_delta_net = models.DecimalField(max_digits=12, decimal_places=2)  # pro-rata, signed
    premium_delta_tax = models.DecimalField(max_digits=12, decimal_places=2)
    premium_delta_total = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=EndorsementStatus.choices, default="PENDING_APPROVAL")
    requested_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    reviewed_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    review_note = models.CharField(max_length=255, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    history = HistoricalRecords()

    class Meta(TimeStampedModel.Meta):
        indexes = [models.Index(fields=["status"])]
        constraints = [
            models.UniqueConstraint(
                fields=["policy"],
                condition=models.Q(status__in=["PENDING_APPROVAL", "PAYMENT_PENDING"]),
                name="endorsement_one_open_per_policy",
            )
        ]

    def __str__(self):
        return self.number
