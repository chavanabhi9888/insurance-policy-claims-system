from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from apps.common.models import TimeStampedModel

USER = settings.AUTH_USER_MODEL


class ProposalStatus(models.TextChoices):
    UNDERWRITING_REVIEW = "UNDERWRITING_REVIEW", "With underwriter"
    PAYMENT_PENDING = "PAYMENT_PENDING", "Awaiting payment"
    ISSUED = "ISSUED", "Policy issued"
    REJECTED = "REJECTED", "Declined"


class Proposal(TimeStampedModel):
    quote = models.OneToOneField("quotes.Quote", on_delete=models.PROTECT, related_name="proposal")
    customer = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="proposals")
    agent = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="sold_proposals"
    )
    start_date = models.DateField()
    nominee_name = models.CharField(max_length=100)
    nominee_relation = models.CharField(max_length=30)
    status = models.CharField(max_length=20, choices=ProposalStatus.choices)
    referral_reason = models.CharField(max_length=200, blank=True)
    reviewed_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    review_note = models.CharField(max_length=255, blank=True)
    history = HistoricalRecords()

    class Meta(TimeStampedModel.Meta):
        indexes = [models.Index(fields=["status"])]

    def __str__(self):
        return f"Proposal {self.pk}"


class PolicyStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    RENEWED = "RENEWED", "Renewed"
    EXPIRED = "EXPIRED", "Expired, renewal window open"
    LAPSED = "LAPSED", "Lapsed"
    CANCELLED = "CANCELLED", "Cancelled"


class Policy(TimeStampedModel):
    number = models.CharField(max_length=24, unique=True)
    proposal = models.OneToOneField(Proposal, on_delete=models.PROTECT, related_name="policy")
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, related_name="policies")
    customer = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="policies")
    agent = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="sold_policies"
    )
    previous_policy = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="renewal"
    )
    status = models.CharField(max_length=10, choices=PolicyStatus.choices, default=PolicyStatus.ACTIVE)
    start_date = models.DateField()
    end_date = models.DateField()
    vehicle_registration = models.CharField(max_length=15, blank=True)
    # Current values; the full trail lives in PolicyVersion.
    sum_insured = models.DecimalField(max_digits=14, decimal_places=2)
    net_premium = models.DecimalField(max_digits=12, decimal_places=2)
    total_premium = models.DecimalField(max_digits=12, decimal_places=2)
    current_version = models.PositiveIntegerField(default=1)
    history = HistoricalRecords()

    class Meta(TimeStampedModel.Meta):
        verbose_name_plural = "policies"
        indexes = [
            models.Index(fields=["status", "end_date"]),
            models.Index(fields=["customer", "status"]),
            models.Index(fields=["start_date"]),
            models.Index(fields=["vehicle_registration"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gt=models.F("start_date")), name="policy_term_valid"
            ),
            models.UniqueConstraint(
                fields=["vehicle_registration", "start_date"],
                condition=models.Q(status="ACTIVE") & ~models.Q(vehicle_registration=""),
                name="policy_one_active_per_vehicle_term",
            ),
        ]

    def __str__(self):
        return self.number


class PolicyVersion(TimeStampedModel):
    """Immutable snapshot of cover as it stood from ``effective_from``."""

    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    effective_from = models.DateField()
    inputs = models.JSONField()
    breakdown = models.JSONField()
    sum_insured = models.DecimalField(max_digits=14, decimal_places=2)
    net_premium = models.DecimalField(max_digits=12, decimal_places=2)
    total_premium = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=100)
    document = models.FileField(upload_to="policies/%Y/%m/", blank=True)

    class Meta:
        ordering = ["policy_id", "version"]
        constraints = [models.UniqueConstraint(fields=["policy", "version"], name="policy_version_unique")]

    def __str__(self):
        return f"{self.policy_id} v{self.version}"


class PremiumKind(models.TextChoices):
    NEW = "NEW", "New business"
    RENEWAL = "RENEWAL", "Renewal"
    ENDORSEMENT = "ENDORSEMENT", "Endorsement"


class PremiumLedger(models.Model):
    """Append-only written premium (excluding tax). The source for GWP and loss ratio."""

    policy = models.ForeignKey(Policy, on_delete=models.PROTECT, related_name="ledger")
    kind = models.CharField(max_length=12, choices=PremiumKind.choices)
    net_amount = models.DecimalField(max_digits=12, decimal_places=2)  # negative for return premium
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2)
    written_on = models.DateField()

    class Meta:
        ordering = ["written_on", "id"]
        indexes = [models.Index(fields=["written_on", "kind"])]

    def __str__(self):
        return f"{self.policy_id} {self.kind} {self.net_amount}"
