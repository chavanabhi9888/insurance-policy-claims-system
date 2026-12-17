from django.db import models

from apps.common.models import TimeStampedModel


class ProductLine(models.TextChoices):
    MOTOR = "MOTOR", "Motor"
    HEALTH = "HEALTH", "Health"


class AddOnBasis(models.TextChoices):
    PERCENT_SUM_INSURED = "PERCENT_SUM_INSURED", "% of IDV / sum insured"
    PERCENT_BASE = "PERCENT_BASE", "% of base premium"
    FLAT = "FLAT", "Flat amount (per member for health)"


class Product(TimeStampedModel):
    code = models.SlugField(max_length=30, unique=True)
    name = models.CharField(max_length=100)
    line = models.CharField(max_length=10, choices=ProductLine.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class AddOn(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="addons")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    basis = models.CharField(max_length=20, choices=AddOnBasis.choices)
    rate = models.DecimalField(max_digits=12, decimal_places=4)
    max_vehicle_age = models.PositiveSmallIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["product_id", "code"]
        constraints = [
            models.UniqueConstraint(fields=["product", "code"], name="addon_code_unique_per_product"),
            models.CheckConstraint(condition=models.Q(rate__gte=0), name="addon_rate_non_negative"),
        ]

    def __str__(self):
        return f"{self.product_id}:{self.code}"


class RateTable(TimeStampedModel):
    """A versioned, immutable-by-convention set of rating rules.

    Quotes keep a reference to the table they were priced with, so endorsements re-rate
    consistently even after newer rates are published.
    """

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="rate_tables")
    version = models.PositiveIntegerField()
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["product_id", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["product", "version"], name="ratetable_version_unique"),
        ]

    def __str__(self):
        return f"{self.product_id} v{self.version}"


class RateRule(models.Model):
    table = models.ForeignKey(RateTable, on_delete=models.CASCADE, related_name="rules")
    factor = models.CharField(max_length=30)
    key = models.CharField(max_length=60, blank=True)
    min_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    max_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    value = models.DecimalField(max_digits=12, decimal_places=4)

    class Meta:
        ordering = ["table_id", "factor", "key", "min_value"]
        constraints = [
            models.UniqueConstraint(
                fields=["table", "factor", "key", "min_value"],
                name="raterule_unique_band",
                nulls_distinct=False,
            ),
        ]

    def __str__(self):
        return f"{self.factor}[{self.key}] {self.min_value}-{self.max_value} = {self.value}"
