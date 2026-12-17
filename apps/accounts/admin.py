from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from simple_history.admin import SimpleHistoryAdmin

from .models import User


@admin.register(User)
class AccountAdmin(SimpleHistoryAdmin, UserAdmin):
    list_display = ["email", "full_name", "role", "kyc_status", "is_active"]
    list_filter = ["role", "kyc_status", "is_active"]
    search_fields = ["email", "full_name", "phone"]
    ordering = ["email"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("full_name", "phone", "role", "city", "pincode", "kyc_status")}),
        ("Access", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = ((None, {"fields": ("email", "full_name", "role", "password1", "password2")}),)
