from django.conf import settings
from django.db import models
from django.utils import timezone


class BookCopy(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        BORROWED = "BORROWED", "Borrowed"
        RESERVED = "RESERVED", "Reserved"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="copies",
    )
    inventory_number = models.CharField(max_length=50, unique=True, db_index=True)
    shelf_location = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Book copies"
        ordering = ["inventory_number"]

    def __str__(self) -> str:
        return f"{self.inventory_number} - {self.book} ({self.status})"


class Borrowing(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        RETURNED = "RETURNED", "Returned"
        OVERDUE = "OVERDUE", "Overdue"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="borrowings",
    )
    copy = models.ForeignKey(
        "circulation.BookCopy",
        on_delete=models.PROTECT,
        related_name="borrowings",
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="issued_borrowings",
    )
    borrowed_at = models.DateTimeField(default=timezone.now, db_index=True)
    due_date = models.DateTimeField(db_index=True)
    returned_at = models.DateTimeField(blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    class Meta:
        ordering = ["-borrowed_at"]

    def __str__(self) -> str:
        return f"{self.user} borrowed {self.copy.inventory_number} ({self.status})"


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"
        FULFILLED = "FULFILLED", "Fulfilled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reservations",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="reservations",
    )
    copy = models.ForeignKey(
        "circulation.BookCopy",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="reservations",
    )
    reserved_at = models.DateTimeField(default=timezone.now, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    class Meta:
        ordering = ["-reserved_at"]

    def __str__(self) -> str:
        return f"{self.user} reserved {self.book} ({self.status})"
