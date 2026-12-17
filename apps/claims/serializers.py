from rest_framework import serializers

from apps.accounts.models import Role, User

from .models import Claim, ClaimDocument, ClaimEvent, DocumentType

MONEY = {"max_digits": 14, "decimal_places": 2}


class ClaimSerializer(serializers.ModelSerializer):
    policy_number = serializers.CharField(source="policy.number")
    product = serializers.CharField(source="policy.product.code")
    surveyor_email = serializers.SerializerMethodField()

    class Meta:
        model = Claim
        fields = [
            "id",
            "number",
            "policy",
            "policy_number",
            "product",
            "status",
            "incident_date",
            "description",
            "provider_name",
            "claimed_amount",
            "assessed_amount",
            "approved_amount",
            "settled_amount",
            "rejection_reason",
            "surveyor_email",
            "reported_at",
            "sla_due_at",
            "sla_breached_at",
        ]

    def get_surveyor_email(self, claim) -> str | None:
        return claim.surveyor.email if claim.surveyor else None


class ClaimCreateSerializer(serializers.Serializer):
    policy_id = serializers.IntegerField()
    incident_date = serializers.DateField()
    description = serializers.CharField(max_length=2000)
    provider_name = serializers.CharField(max_length=150)
    claimed_amount = serializers.DecimalField(**MONEY, min_value=1)


class NoteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=255, required=False, default="", allow_blank=True)


class AssignSerializer(serializers.Serializer):
    surveyor_id = serializers.PrimaryKeyRelatedField(
        source="surveyor", queryset=User.objects.filter(role=Role.SURVEYOR, is_active=True)
    )


class SurveySerializer(serializers.Serializer):
    findings = serializers.CharField(max_length=5000)
    estimated_loss = serializers.DecimalField(**MONEY, min_value=0)


class ApproveSerializer(NoteSerializer):
    amount = serializers.DecimalField(**MONEY, min_value=1, required=False)


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


class SettleSerializer(serializers.Serializer):
    payout_reference = serializers.CharField(max_length=64)


class DocumentUploadSerializer(serializers.Serializer):
    doc_type = serializers.ChoiceField(choices=DocumentType.choices)
    file = serializers.FileField()


class DocumentSerializer(serializers.ModelSerializer):
    verified = serializers.SerializerMethodField()

    class Meta:
        model = ClaimDocument
        fields = ["id", "doc_type", "original_name", "size", "verified", "created_at"]

    def get_verified(self, document) -> bool:
        return document.verified_by_id is not None


class TimelineSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.role")

    class Meta:
        model = ClaimEvent
        fields = ["from_status", "to_status", "actor", "note", "created_at"]


class AuditSerializer(serializers.Serializer):
    at = serializers.DateTimeField()
    by = serializers.CharField(allow_null=True)
    action = serializers.CharField()
    changes = serializers.ListField(child=serializers.DictField())
