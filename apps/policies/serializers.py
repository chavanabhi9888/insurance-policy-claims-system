from rest_framework import serializers

from .models import Policy, PolicyVersion, Proposal


class ProposalCreateSerializer(serializers.Serializer):
    quote_id = serializers.IntegerField()
    start_date = serializers.DateField()
    nominee_name = serializers.CharField(max_length=100)
    nominee_relation = serializers.CharField(max_length=30)


class ProposalReviewSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    note = serializers.CharField(max_length=255, required=False, default="", allow_blank=True)


class ProposalSerializer(serializers.ModelSerializer):
    quote_number = serializers.CharField(source="quote.number")
    total_premium = serializers.DecimalField(source="quote.total_premium", max_digits=12, decimal_places=2)
    policy_id = serializers.SerializerMethodField()

    class Meta:
        model = Proposal
        fields = [
            "id",
            "quote",
            "quote_number",
            "status",
            "start_date",
            "nominee_name",
            "nominee_relation",
            "referral_reason",
            "review_note",
            "total_premium",
            "policy_id",
            "created_at",
        ]

    def get_policy_id(self, proposal) -> int | None:
        policy = getattr(proposal, "policy", None)
        return policy.pk if policy else None


class PolicySerializer(serializers.ModelSerializer):
    product = serializers.CharField(source="product.code")
    customer_email = serializers.CharField(source="customer.email")

    class Meta:
        model = Policy
        fields = [
            "id",
            "number",
            "product",
            "customer_email",
            "status",
            "start_date",
            "end_date",
            "vehicle_registration",
            "sum_insured",
            "net_premium",
            "total_premium",
            "current_version",
            "previous_policy",
            "created_at",
        ]


class PolicyVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PolicyVersion
        fields = [
            "version",
            "effective_from",
            "reason",
            "sum_insured",
            "net_premium",
            "total_premium",
            "inputs",
            "breakdown",
            "created_at",
        ]
