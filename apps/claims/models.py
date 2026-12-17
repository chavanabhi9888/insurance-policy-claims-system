import uuid

from django.conf import settings
from django.db import models
from django_fsm import FSMField, FSMModelMixin, transition
from simple_history.models import HistoricalRecords

from apps.common.models import TimeStampedModel

USER = settings.AUTH_USER_MODEL


class ClaimStatus(models.TextChoices):
    FNOL = "FNOL", "First notification of loss"
    DOCUMENTS_PENDING = "DOCUMENTS_PENDING", "Documents pending"
    SURVEY = "SURVEY", "Under survey"
    ASSESSMENT = "ASSESSMENT", "Under assessment"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    SETTLED = "SETTLED", "Settled"
    CLOSED = "CLOSED", "Closed"


S = ClaimStatus
UNDECIDED = [S.FNOL, S.DOCUMENTS_PENDING, S.SURVEY, S.ASSESSMENT]


class Claim(FSMModelMixin, TimeStampedModel):
    number = models.CharField(max_length=24, unique=True)
    policy = models.ForeignKey("policies.Policy", on_delete=models.PROTECT, related_name="claims")
    policy_version = models.ForeignKey("policies.PolicyVersion", on_delete=models.PROTECT, related_name="+")
    claimant = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="claims")
    # protected: status can only change through the transition methods below
    status = FSMField(max_length=20, choices=ClaimStatus.choices, default=S.FNOL, protected=True)
    incident_date = models.DateField()
    description = models.TextField()
    provider_name = models.CharField(max_length=150, help_text="Garage or hospital")
    claimed_amount = models.DecimalField(max_digits=14, decimal_places=2)
    surveyor = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="surveys"
    )
    assessed_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    approved_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    settled_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    payout_reference = models.CharField(max_length=64, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)
    decided_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reported_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    sla_due_at = models.DateTimeField(null=True, blank=True)
    sla_breached_at = models.DateTimeField(null=True, blank=True)
    history = HistoricalRecords()

    class Meta(TimeStampedModel.Meta):
        indexes = [
            models.Index(fields=["status", "sla_due_at"]),
            models.Index(fields=["surveyor", "status"]),
            models.Index(fields=["policy", "incident_date"]),
            models.Index(fields=["provider_name"]),
            models.Index(fields=["claimant", "reported_at"]),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(claimed_amount__gt=0), name="claim_amount_positive"),
            models.CheckConstraint(
                condition=models.Q(approved_amount__isnull=True) | models.Q(approved_amount__gt=0),
                name="claim_approved_positive",
            ),
            models.UniqueConstraint(
                fields=["payout_reference"],
                condition=~models.Q(payout_reference=""),
                name="claim_payout_reference_unique",
            ),
        ]

    def __str__(self):
        return self.number

    @transition(field=status, source=S.FNOL, target=S.DOCUMENTS_PENDING)
    def request_documents(self):
        pass

    @transition(field=status, source=S.DOCUMENTS_PENDING, target=S.SURVEY)
    def start_survey(self, surveyor):
        self.surveyor = surveyor

    @transition(field=status, source=S.SURVEY, target=S.ASSESSMENT)
    def complete_survey(self, assessed_amount):
        self.assessed_amount = assessed_amount

    @transition(field=status, source=S.ASSESSMENT, target=S.APPROVED)
    def approve(self, amount, by, at):
        self.approved_amount, self.decided_by, self.decided_at = amount, by, at

    @transition(field=status, source=UNDECIDED, target=S.REJECTED)
    def reject(self, reason, by, at):
        self.rejection_reason, self.decided_by, self.decided_at = reason, by, at

    @transition(field=status, source=S.APPROVED, target=S.SETTLED)
    def settle(self, reference, at):
        self.settled_amount, self.payout_reference, self.settled_at = self.approved_amount, reference, at

    @transition(field=status, source=[S.SETTLED, S.REJECTED], target=S.CLOSED)
    def close(self, at):
        self.closed_at = at

    @transition(field=status, source=[S.FNOL, S.DOCUMENTS_PENDING], target=S.CLOSED)
    def withdraw(self, at):
        self.closed_at = at


class ClaimEvent(models.Model):
    """Business timeline; field-level audit lives in the history table."""

    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    actor = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.claim_id}: {self.from_status} -> {self.to_status}"


class DocumentType(models.TextChoices):
    CLAIM_FORM = "CLAIM_FORM", "Claim form"
    DRIVING_LICENCE = "DRIVING_LICENCE", "Driving licence"
    REPAIR_ESTIMATE = "REPAIR_ESTIMATE", "Repair estimate"
    DISCHARGE_SUMMARY = "DISCHARGE_SUMMARY", "Discharge summary"
    HOSPITAL_BILL = "HOSPITAL_BILL", "Hospital bill"
    PHOTO = "PHOTO", "Photograph"
    OTHER = "OTHER", "Other"


def claim_upload_path(instance, filename: str) -> str:
    extension = filename.rsplit(".", 1)[-1].lower()
    return f"claims/{instance.claim_id}/{uuid.uuid4().hex}.{extension}"  # never trust client file names


class ClaimDocument(TimeStampedModel):
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=20, choices=DocumentType.choices)
    file = models.FileField(upload_to=claim_upload_path)
    original_name = models.CharField(max_length=150)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    verified_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    history = HistoricalRecords()

    def __str__(self):
        return f"{self.claim_id}:{self.doc_type}"


class SurveyReport(TimeStampedModel):
    claim = models.OneToOneField(Claim, on_delete=models.CASCADE, related_name="survey_report")
    surveyor = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    findings = models.TextField()
    estimated_loss = models.DecimalField(max_digits=14, decimal_places=2)

    def __str__(self):
        return f"Survey for {self.claim_id}"
