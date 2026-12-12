from django.contrib import admin

from apps.core.models import ActivityLog, LibrarySetting


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("action", "user", "target_model", "target_id", "ip_address", "created_at")
    list_filter = ("action", "target_model", "created_at")
    search_fields = ("action", "target_model", "target_id", "details", "user__username")


@admin.register(LibrarySetting)
class LibrarySettingAdmin(admin.ModelAdmin):
    list_display = ("key", "value", "updated_at")
    search_fields = ("key", "value", "description")
