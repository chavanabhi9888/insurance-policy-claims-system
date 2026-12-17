from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import Policy, PolicyVersion, Proposal


class VersionInline(admin.TabularInline):
    model = PolicyVersion
    extra = 0
    can_delete = False
    fields = ["version", "effective_from", "reason", "total_premium"]
    readonly_fields = fields


@admin.register(Policy)
class PolicyAdmin(SimpleHistoryAdmin):
    list_display = ["number", "customer", "product", "status", "start_date", "end_date", "total_premium"]
    list_filter = ["status", "product"]
    search_fields = ["number", "customer__email", "vehicle_registration"]
    list_select_related = ["customer", "product"]
    inlines = [VersionInline]


@admin.register(Proposal)
class ProposalAdmin(SimpleHistoryAdmin):
    list_display = ["id", "customer", "status", "referral_reason", "created_at"]
    list_filter = ["status"]
    list_select_related = ["customer"]
