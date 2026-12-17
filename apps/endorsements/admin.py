from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import Endorsement


@admin.register(Endorsement)
class EndorsementAdmin(SimpleHistoryAdmin):
    list_display = ["number", "policy", "endorsement_type", "status", "premium_delta_total"]
    list_filter = ["status", "endorsement_type"]
    search_fields = ["number", "policy__number"]
    list_select_related = ["policy"]
