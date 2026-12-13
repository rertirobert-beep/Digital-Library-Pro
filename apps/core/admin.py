from django.contrib import admin

from apps.core.models import ActivityLog, LibrarySetting, PaymentTransaction, UserSubscription


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("action", "user", "target_model", "target_id", "ip_address", "created_at")
    list_filter = ("action", "target_model", "created_at")
    search_fields = ("action", "target_model", "target_id", "details", "user__username")


@admin.register(LibrarySetting)
class LibrarySettingAdmin(admin.ModelAdmin):
    list_display = ("key", "value", "updated_at")
    search_fields = ("key", "value", "description")


@admin.register(UserSubscription)
class UserSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "is_active", "expires_at", "updated_at")
    list_filter = ("plan", "is_active")
    search_fields = ("user__username", "user__email")


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ("receipt_code", "user", "plan_name", "amount_kzt", "method", "status", "created_at")
    list_filter = ("method", "status", "created_at")
    search_fields = ("receipt_code", "user__username", "plan_name")
