from django.contrib import admin

from apps.catalog.models import Author, Book, Category, Review


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "icon", "created_at")
    search_fields = ("name", "slug", "description")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    list_display = ("full_name", "country", "slug", "created_at")
    list_filter = ("country",)
    search_fields = ("full_name", "country", "bio")
    prepopulated_fields = {"slug": ("full_name",)}


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "category",
        "language",
        "source_type",
        "format",
        "publication_year",
        "pages_count",
        "is_available",
        "views_count",
    )
    list_filter = ("category", "language", "source_type", "format", "is_available")
    search_fields = ("title", "isbn", "publisher", "subject", "authors__full_name")
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ("authors",)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("book", "user", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("book__title", "user__username", "comment")
