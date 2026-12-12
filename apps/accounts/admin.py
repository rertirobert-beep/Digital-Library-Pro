from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "username",
        "email",
        "role",
        "student_id",
        "department",
        "is_active",
        "is_staff",
        "created_at",
    )
    list_filter = ("role", "is_staff", "is_superuser", "is_active", "department")
    search_fields = ("username", "email", "first_name", "last_name", "student_id", "department")
    ordering = ("-created_at",)
    readonly_fields = ("created_at", "updated_at", "last_login", "date_joined")

    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "LIBRORA Profile",
            {
                "fields": (
                    "role",
                    "student_id",
                    "department",
                    "avatar",
                    "reading_goal_books",
                    "created_at",
                    "updated_at",
                )
            },
        ),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (
            "LIBRORA Profile",
            {
                "fields": (
                    "email",
                    "role",
                    "student_id",
                    "department",
                    "reading_goal_books",
                )
            },
        ),
    )
