from django.contrib import admin

from apps.reader.models import ReadingProgress, ReadingSession


@admin.register(ReadingProgress)
class ReadingProgressAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "book",
        "current_page",
        "total_pages",
        "progress_percent",
        "is_completed",
        "last_read_at",
    )
    list_filter = ("is_completed", "last_read_at")
    search_fields = ("user__username", "book__title")


@admin.register(ReadingSession)
class ReadingSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "started_at", "duration_minutes", "pages_read")
    list_filter = ("started_at",)
    search_fields = ("user__username", "book__title")
