from django.conf import settings
from django.db import models


class ShelfItem(models.Model):
    class Status(models.TextChoices):
        FAVORITE = "FAVORITE", "Favorite"
        READING = "READING", "Currently Reading"
        COMPLETED = "COMPLETED", "Completed"
        WANT_TO_READ = "WANT_TO_READ", "Want to Read"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="shelf_items",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="shelf_items",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.WANT_TO_READ,
        db_index=True,
    )
    added_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-added_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "book", "status"],
                name="unique_user_book_shelf_status",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.book} [{self.status}]"


class Collection(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="collections",
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "name"],
                name="unique_user_collection_name",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.user})"


class CollectionBook(models.Model):
    collection = models.ForeignKey(
        "bookshelf.Collection",
        on_delete=models.CASCADE,
        related_name="collection_books",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="collection_entries",
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-added_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["collection", "book"],
                name="unique_collection_book",
            )
        ]

    def __str__(self) -> str:
        return f"{self.collection.name} -> {self.book}"
