from rest_framework import serializers

from .models import AddOn, Product, RateRule, RateTable


class AddOnSerializer(serializers.ModelSerializer):
    class Meta:
        model = AddOn
        fields = ["code", "name", "basis", "rate", "max_vehicle_age"]


class ProductSerializer(serializers.ModelSerializer):
    addons = AddOnSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = ["code", "name", "line", "addons"]


class RateRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = RateRule
        fields = ["factor", "key", "min_value", "max_value", "value"]


class RateTableSerializer(serializers.ModelSerializer):
    product = serializers.SlugRelatedField(slug_field="code", queryset=Product.objects.all())
    rules = RateRuleSerializer(many=True)

    class Meta:
        model = RateTable
        fields = ["id", "product", "version", "effective_from", "is_active", "rules"]
        read_only_fields = ["version", "is_active"]
        validators: list = []
