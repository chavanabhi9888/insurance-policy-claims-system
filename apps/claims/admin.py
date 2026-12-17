from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import Claim, ClaimDocument, ClaimEvent


class DocumentInline(admin.TabularInline):
    model = ClaimDocument
    extra = 0
    fields = ["doc_type", "original_name", "verified_by"]
    readonly_fields = fields


class EventInline(admin.TabularInline):
    model = ClaimEvent
    extra = 0
    can_delete = False
    readonly_fields = ["from_status", "to_status", "actor", "note", "created_at"]


@admin.register(Claim)
class ClaimAdmin(SimpleHistoryAdmin):
    list_display = ["number", "policy", "status", "claimed_amount", "approved_amount", "sla_due_at"]
    list_filter = ["status"]
    search_fields = ["number", "policy__number", "provider_name"]
    list_select_related = ["policy"]
    # money and state change only through the service layer
    readonly_fields = [
        "status",
        "claimed_amount",
        "assessed_amount",
        "approved_amount",
        "settled_amount",
        "payout_reference",
    ]
    inlines = [DocumentInline, EventInline]
