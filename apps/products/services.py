from django.db import transaction
from django.db.models import Max

from apps.common.exceptions import DomainError

from .models import Product, RateRule, RateTable


@transaction.atomic
def publish_rate_table(*, product: Product, effective_from, rules: list[dict]) -> RateTable:
    """Rates are never edited in place; every change is published as a new version."""
    if not rules:
        raise DomainError("A rate table needs at least one rule.", code="empty_rate_table")
    Product.objects.select_for_update().get(pk=product.pk)
    latest = RateTable.objects.filter(product=product).aggregate(v=Max("version"))["v"] or 0
    table = RateTable.objects.create(product=product, version=latest + 1, effective_from=effective_from)
    RateRule.objects.bulk_create(RateRule(table=table, **rule) for rule in rules)
    return table
