from django.contrib import admin

from .models import Quote


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    list_display = ["number", "product", "customer", "status", "total_premium", "created_at"]
    list_filter = ["status", "product"]
    search_fields = ["number", "customer__email"]
    list_select_related = ["product", "customer"]
    readonly_fields = ["inputs", "breakdown"]
