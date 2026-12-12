from django.conf import settings
from django.db import models
from django.utils import timezone


class ReadingProgress(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reading_progress",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="reading_progress",
    )
    current_page = models.PositiveIntegerField(default=1)
    total_pages = models.PositiveIntegerField(default=1)
    progress_percent = models.FloatField(default=0.0)
    last_read_at = models.DateTimeField(auto_now=True, db_index=True)
    is_completed = models.BooleanField(default=False, db_index=True)

    class Meta:
        verbose_name_plural = "Reading progress"
        ordering = ["-last_read_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "book"],
                name="unique_user_book_reading_progress",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.book} ({self.progress_percent:.1f}%)"


class ReadingSession(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reading_sessions",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="reading_sessions",
    )
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    pages_read = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"{self.user} read {self.book} ({self.duration_minutes}m)"
