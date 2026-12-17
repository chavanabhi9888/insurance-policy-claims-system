from django.contrib import admin

from .models import CommissionEntry, CommissionRule, PayoutStatement


@admin.register(CommissionRule)
class CommissionRuleAdmin(admin.ModelAdmin):
    list_display = ["product", "business_type", "rate_percent", "effective_from"]


@admin.register(PayoutStatement)
class PayoutStatementAdmin(admin.ModelAdmin):
    list_display = ["agent", "period", "net_amount", "status"]
    list_filter = ["status"]


@admin.register(CommissionEntry)
class CommissionEntryAdmin(admin.ModelAdmin):
    list_display = ["agent", "policy", "amount", "earned_on", "statement"]
    list_select_related = ["agent", "policy", "statement"]
