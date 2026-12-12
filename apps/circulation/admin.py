from django.contrib import admin

from apps.circulation.models import BookCopy, Borrowing, Reservation


@admin.register(BookCopy)
class BookCopyAdmin(admin.ModelAdmin):
    list_display = ("inventory_number", "book", "shelf_location", "status", "created_at")
    list_filter = ("status", "shelf_location")
    search_fields = ("inventory_number", "book__title", "shelf_location")


@admin.register(Borrowing)
class BorrowingAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "copy",
        "issued_by",
        "borrowed_at",
        "due_date",
        "returned_at",
        "status",
    )
    list_filter = ("status", "borrowed_at", "due_date")
    search_fields = ("user__username", "copy__inventory_number", "copy__book__title")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "copy", "reserved_at", "expires_at", "status")
    list_filter = ("status", "reserved_at", "expires_at")
    search_fields = ("user__username", "book__title", "copy__inventory_number")
