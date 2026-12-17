from django.utils import timezone

from apps.common.exceptions import DomainError
from apps.quotes.engine.types import AddOnSpec, RateBook, Rule

from .models import Product, RateTable


def active_products():
    return Product.objects.filter(is_active=True).prefetch_related("addons")


def current_rate_table(product: Product, on=None) -> RateTable:
    table = (
        RateTable.objects.filter(
            product=product, is_active=True, effective_from__lte=on or timezone.localdate()
        )
        .order_by("-effective_from", "-version")
        .first()
    )
    if table is None:
        raise DomainError("No rates are published for this product.", code="rates_unavailable")
    return table


def rate_book(table: RateTable) -> RateBook:
    rows = table.rules.values_list("factor", "key", "min_value", "max_value", "value")
    return RateBook(tuple(Rule(*row) for row in rows))


def addon_specs(product: Product) -> dict[str, AddOnSpec]:
    return {
        a.code: AddOnSpec(a.code, a.name, a.basis, a.rate, a.max_vehicle_age)
        for a in product.addons.filter(is_active=True)
    }
