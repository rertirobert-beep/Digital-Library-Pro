from django.contrib import admin

from apps.bookshelf.models import Collection, CollectionBook, ShelfItem


@admin.register(ShelfItem)
class ShelfItemAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "status", "added_at")
    list_filter = ("status", "added_at")
    search_fields = ("user__username", "book__title")


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "created_at")
    search_fields = ("name", "description", "user__username")


@admin.register(CollectionBook)
class CollectionBookAdmin(admin.ModelAdmin):
    list_display = ("collection", "book", "added_at")
    search_fields = ("collection__name", "book__title")
