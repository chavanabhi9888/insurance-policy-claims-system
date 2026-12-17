from decimal import Decimal

from django.utils import timezone

from apps.products.models import Product, ProductLine

from .models import BusinessType, CommissionRule

# illustrative percentages
DEFAULT_RATES = {
    (ProductLine.MOTOR, BusinessType.NEW): "15",
    (ProductLine.MOTOR, BusinessType.RENEWAL): "12",
    (ProductLine.HEALTH, BusinessType.NEW): "15",
    (ProductLine.HEALTH, BusinessType.RENEWAL): "10",
}


def load_commission_rules() -> None:
    since = timezone.localdate().replace(year=2020, month=1, day=1)
    for product in Product.objects.all():
        for (line, business), rate in DEFAULT_RATES.items():
            if product.line == line:
                CommissionRule.objects.get_or_create(
                    product=product,
                    business_type=business,
                    effective_from=since,
                    defaults={"rate_percent": Decimal(rate)},
                )
