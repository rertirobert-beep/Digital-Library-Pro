from django.contrib import admin

from apps.annotations.models import Bookmark, Highlight, Note


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "page_number", "label", "created_at")
    search_fields = ("user__username", "book__title", "label")


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "book", "page_number", "updated_at")
    search_fields = ("title", "content", "user__username", "book__title")


@admin.register(Highlight)
class HighlightAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "page_number", "color", "created_at")
    list_filter = ("color", "created_at")
    search_fields = ("selected_text", "note_text", "user__username", "book__title")
