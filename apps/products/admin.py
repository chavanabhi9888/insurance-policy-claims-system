from django.contrib import admin

from .models import AddOn, Product, RateRule, RateTable


class AddOnInline(admin.TabularInline):
    model = AddOn
    extra = 0


class RateRuleInline(admin.TabularInline):
    model = RateRule
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "line", "is_active"]
    inlines = [AddOnInline]


@admin.register(RateTable)
class RateTableAdmin(admin.ModelAdmin):
    list_display = ["product", "version", "effective_from", "is_active"]
    inlines = [RateRuleInline]
