from rest_framework import serializers

from apps.quotes.serializers import MemberSerializer, to_json

from .models import Endorsement, EndorsementType

REQUIRED_FIELD = {
    "ADD_ADDON": "addon",
    "REMOVE_ADDON": "addon",
    "CHANGE_CITY": "city",
    "CHANGE_SUM_INSURED": "sum_insured",
    "ADD_MEMBER": "member",
    "REMOVE_MEMBER": "member_index",
}


class ChangesSerializer(serializers.Serializer):
    addon = serializers.CharField(max_length=30, required=False)
    city = serializers.CharField(max_length=80, required=False)
    sum_insured = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=1)
    member = MemberSerializer(required=False)
    member_index = serializers.IntegerField(required=False, min_value=0)


class EndorsementCreateSerializer(serializers.Serializer):
    policy_id = serializers.IntegerField()
    endorsement_type = serializers.ChoiceField(choices=EndorsementType.choices)
    effective_date = serializers.DateField()
    changes = ChangesSerializer()

    def validate(self, attrs):
        field = REQUIRED_FIELD[attrs["endorsement_type"]]
        if field not in attrs["changes"]:
            raise serializers.ValidationError({"changes": {field: "This field is required."}})
        attrs["changes"] = {field: to_json(attrs["changes"][field])}
        return attrs


class EndorsementReviewSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=255, required=False, default="", allow_blank=True)


class EndorsementSerializer(serializers.ModelSerializer):
    policy_number = serializers.CharField(source="policy.number")

    class Meta:
        model = Endorsement
        fields = [
            "id",
            "number",
            "policy",
            "policy_number",
            "endorsement_type",
            "changes",
            "effective_date",
            "premium_delta_net",
            "premium_delta_tax",
            "premium_delta_total",
            "status",
            "review_note",
            "applied_at",
            "created_at",
        ]
