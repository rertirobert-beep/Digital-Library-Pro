from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count
from django.shortcuts import render

from apps.catalog.models import Book, Category
from apps.reader.models import ReadingProgress
from apps.recommendations.engine import get_recommendations_for_user


@login_required
def home_view(request):
    user = request.user

    continue_reading = list(
        ReadingProgress.objects.filter(user=user, is_completed=False)
        .select_related("book", "book__category")
        .prefetch_related("book__authors")
        .order_by("-last_read_at")[:5]
    )
    spotlight_progress = continue_reading[0] if continue_reading else None
    remaining_continue_reading = continue_reading[1:]

    base_books_qs = (
        Book.objects.select_related("category")
        .prefetch_related("authors")
        .annotate(avg_rating=Avg("reviews__rating"))
    )

    top_2026_books = list(base_books_qs.order_by("-views_count", "title")[:6])
    top_ids = {b.pk for b in top_2026_books}

    winter_reads = list(
        base_books_qs.filter(source_type=Book.SourceType.WORLD)
        .exclude(pk__in=top_ids)
        .order_by("-views_count", "title")[:6]
    )
    if len(winter_reads) < 6:
        winter_reads = list(
            base_books_qs.filter(source_type=Book.SourceType.WORLD)
            .order_by("-views_count", "title")[:6]
        )

    new_releases = list(
        base_books_qs.order_by("-publication_year", "-created_at", "title")[:6]
    )
    university_books = list(
        base_books_qs.filter(source_type=Book.SourceType.UNIVERSITY)
        .order_by("-views_count", "title")[:6]
    )

    recommended_books = get_recommendations_for_user(user, limit=6)
    categories = Category.objects.annotate(book_count=Count("books")).order_by("-book_count", "name")

    context = {
        "spotlight_progress": spotlight_progress,
        "continue_reading": remaining_continue_reading,
        "recommended_books": recommended_books,
        "top_2026_books": top_2026_books,
        "winter_reads": winter_reads,
        "new_releases": new_releases,
        "university_books": university_books,
        "categories": categories,
        "total_books_count": Book.objects.count(),
        "audio_ready_count": Book.objects.exclude(pdf_file="").count(),
        "university_count": Book.objects.filter(source_type=Book.SourceType.UNIVERSITY).count(),
        "world_count": Book.objects.filter(source_type=Book.SourceType.WORLD).count(),
    }
    return render(request, "dashboard/home.html", context)
