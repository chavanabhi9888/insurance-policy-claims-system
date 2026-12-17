from rest_framework import serializers

from apps.products.models import Product, ProductLine

from .models import Quote


class MotorInputSerializer(serializers.Serializer):
    registration_number = serializers.RegexField(r"^[A-Za-z]{2}[0-9]{1,2}[A-Za-z]{0,3}[0-9]{4}$")
    make_model = serializers.CharField(max_length=80)
    ex_showroom_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=50000)
    engine_cc = serializers.IntegerField(min_value=50, max_value=8000)
    registration_date = serializers.DateField()
    city = serializers.CharField(max_length=80)
    ncb_years = serializers.IntegerField(min_value=0, max_value=20, default=0)
    declared_idv = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    addons = serializers.ListField(child=serializers.CharField(max_length=30), required=False, default=list)


class MemberSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    relation = serializers.ChoiceField(choices=["self", "spouse", "child", "parent"])
    date_of_birth = serializers.DateField()


class HealthInputSerializer(serializers.Serializer):
    members = MemberSerializer(many=True, allow_empty=False, max_length=8)
    sum_insured = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=100000)
    city = serializers.CharField(max_length=80)
    addons = serializers.ListField(child=serializers.CharField(max_length=30), required=False, default=list)


def to_json(value):
    """Make validated data JSON-safe (dates and Decimals as strings)."""
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_json(v) for v in value]
    if value is None or isinstance(value, bool | int | str):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


class QuoteCreateSerializer(serializers.Serializer):
    product = serializers.SlugRelatedField(slug_field="code", queryset=Product.objects.filter(is_active=True))
    customer_email = serializers.EmailField(required=False)
    motor = MotorInputSerializer(required=False)
    health = HealthInputSerializer(required=False)

    def validate(self, attrs):
        key = "motor" if attrs["product"].line == ProductLine.MOTOR else "health"
        other = "health" if key == "motor" else "motor"
        if key not in attrs or other in attrs:
            raise serializers.ValidationError({key: f"Send '{key}' details (only) for this product."})
        attrs["inputs"] = to_json(attrs.pop(key))
        return attrs


class QuoteSerializer(serializers.ModelSerializer):
    product = serializers.CharField(source="product.code")
    customer_email = serializers.CharField(source="customer.email")
    is_expired = serializers.BooleanField()

    class Meta:
        model = Quote
        fields = [
            "id",
            "number",
            "product",
            "customer_email",
            "status",
            "is_expired",
            "sum_insured",
            "net_premium",
            "tax_amount",
            "total_premium",
            "rated_on",
            "valid_until",
            "inputs",
            "breakdown",
            "created_at",
        ]
