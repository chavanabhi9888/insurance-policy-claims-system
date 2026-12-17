from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import FraudFlag


@admin.register(FraudFlag)
class FraudFlagAdmin(SimpleHistoryAdmin):
    list_display = ["claim", "rule_code", "severity", "status"]
    list_filter = ["status", "severity", "rule_code"]
    list_select_related = ["claim"]
