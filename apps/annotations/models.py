from django.conf import settings
from django.db import models


class Bookmark(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bookmarks",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="bookmarks",
    )
    page_number = models.PositiveIntegerField()
    label = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["book", "page_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "book", "page_number"],
                name="unique_user_book_page_bookmark",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.book} (p.{self.page_number})"


class Note(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notes",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="notes",
    )
    page_number = models.PositiveIntegerField(blank=True, null=True, db_index=True)
    title = models.CharField(max_length=200)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.book})"


class Highlight(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="highlights",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="highlights",
    )
    page_number = models.PositiveIntegerField(db_index=True)
    selected_text = models.TextField()
    color = models.CharField(max_length=30, default="yellow")
    note_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        snippet = self.selected_text[:40]
        return f"{self.book} p.{self.page_number}: {snippet}"
