from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, db_index=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=60, blank=True, default="book-open")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Author(models.Model):
    full_name = models.CharField(max_length=180, db_index=True)
    slug = models.SlugField(max_length=200, unique=True, db_index=True)
    bio = models.TextField(blank=True)
    country = models.CharField(max_length=100, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self) -> str:
        return self.full_name


class Book(models.Model):
    class Language(models.TextChoices):
        KZ = "KZ", "Kazakh"
        RU = "RU", "Russian"
        EN = "EN", "English"

    class SourceType(models.TextChoices):
        UNIVERSITY = "UNIVERSITY", "University Collection"
        WORLD = "WORLD", "World Library"

    class Format(models.TextChoices):
        PDF = "PDF", "Digital PDF"
        PHYSICAL = "PHYSICAL", "Physical Copy"
        BOTH = "BOTH", "PDF & Physical"

    title = models.CharField(max_length=255, db_index=True)
    slug = models.SlugField(max_length=280, unique=True, db_index=True)
    authors = models.ManyToManyField("catalog.Author", related_name="books")
    category = models.ForeignKey(
        "catalog.Category",
        on_delete=models.PROTECT,
        related_name="books",
    )
    description = models.TextField(blank=True)
    isbn = models.CharField(max_length=32, blank=True, null=True, unique=True)
    publisher = models.CharField(max_length=160, blank=True)
    publication_year = models.PositiveIntegerField(blank=True, null=True, db_index=True)
    subject = models.CharField(max_length=160, blank=True, db_index=True)
    language = models.CharField(
        max_length=10,
        choices=Language.choices,
        default=Language.EN,
        db_index=True,
    )
    source_type = models.CharField(
        max_length=20,
        choices=SourceType.choices,
        default=SourceType.UNIVERSITY,
        db_index=True,
    )
    pages_count = models.PositiveIntegerField(default=1)
    format = models.CharField(
        max_length=20,
        choices=Format.choices,
        default=Format.BOTH,
        db_index=True,
    )
    cover_image = models.ImageField(upload_to="covers/", blank=True, null=True)
    pdf_file = models.FileField(upload_to="books/", blank=True, null=True)
    is_available = models.BooleanField(default=True, db_index=True)
    is_pro = models.BooleanField(default=False, db_index=True)
    price_kzt = models.PositiveIntegerField(default=0)
    views_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "title"]

    def __str__(self) -> str:
        return self.title


class Review(models.Model):
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["book", "user"],
                name="unique_book_user_review",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} -> {self.book} ({self.rating}/5)"
