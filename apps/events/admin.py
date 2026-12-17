from django.contrib import admin

from .models import OutboxEvent


@admin.register(OutboxEvent)
class OutboxAdmin(admin.ModelAdmin):
    list_display = ["event_type", "key", "created_at", "published_at", "attempts"]
    list_filter = ["event_type"]
    readonly_fields = ["event_type", "key", "payload", "created_at", "published_at", "last_error"]
