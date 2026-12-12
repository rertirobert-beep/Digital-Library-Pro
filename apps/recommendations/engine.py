from collections import Counter

from django.db.models import Avg, Q

from apps.bookshelf.models import ShelfItem
from apps.catalog.models import Book, Review
from apps.reader.models import ReadingProgress


def get_recommendations_for_user(user, limit: int = 6) -> list[dict]:
    """Return personalized book recommendations with human-readable reasons.

    Pure Python + Django ORM weighted heuristic with cold-start fallback.
    """
    progress_rows = list(
        ReadingProgress.objects.filter(user=user).select_related("book", "book__category").prefetch_related("book__authors")
    )
    shelf_rows = list(
        ShelfItem.objects.filter(user=user).select_related("book", "book__category").prefetch_related("book__authors")
    )
    high_reviews = list(
        Review.objects.filter(user=user, rating__gte=4).select_related("book", "book__category").prefetch_related("book__authors")
    )

    completed_ids = {p.book_id for p in progress_rows if p.is_completed}
    completed_ids |= {
        s.book_id for s in shelf_rows if s.status == ShelfItem.Status.COMPLETED
    }
    in_progress_ids = {p.book_id for p in progress_rows if not p.is_completed}

    pref_categories: Counter[int] = Counter()
    pref_authors: Counter[int] = Counter()
    pref_languages: Counter[str] = Counter()
    pref_sources: Counter[str] = Counter()

    def _absorb(book: Book, weight: int = 1):
        pref_categories[book.category_id] += weight
        for author in book.authors.all():
            pref_authors[author.pk] += weight
        pref_languages[book.language] += weight
        pref_sources[book.source_type] += weight

    for p in progress_rows:
        _absorb(p.book, weight=1)
    for s in shelf_rows:
        w = 2 if s.status == ShelfItem.Status.FAVORITE else 1
        _absorb(s.book, weight=w)
    for r in high_reviews:
        _absorb(r.book, weight=2)

    has_history = bool(pref_categories or pref_authors)

    candidates_qs = (
        Book.objects.filter(is_available=True)
        .exclude(pk__in=completed_ids)
        .select_related("category")
        .prefetch_related("authors")
        .annotate(avg_rating=Avg("reviews__rating"))
    )
    candidates = list(candidates_qs)
    if not candidates:
        candidates = list(
            Book.objects.select_related("category")
            .prefetch_related("authors")
            .annotate(avg_rating=Avg("reviews__rating"))[:limit]
        )

    max_views = max((b.views_count for b in candidates), default=1) or 1

    # Cold-start fallback for users with zero history/favorites/reviews
    if not has_history:
        ranked = sorted(
            candidates,
            key=lambda b: (
                ((b.avg_rating or 0.0) / 5.0) * 2.0 + (b.views_count / max_views) * 2.0,
                b.views_count,
            ),
            reverse=True,
        )[:limit]
        results = []
        for book in ranked:
            if book.avg_rating:
                reason = f"Highly rated in {book.category.name}"
            else:
                reason = f"Popular in {book.get_source_type_display()}"
            results.append({"book": book, "score": round(book.views_count / max_views, 2), "reason": reason})
        return results

    top_language = pref_languages.most_common(1)[0][0] if pref_languages else None
    top_source = pref_sources.most_common(1)[0][0] if pref_sources else None

    scored = []
    for book in candidates:
        score = 0.0
        reason = f"Popular in {book.get_source_type_display()}"

        cat_match = book.category_id in pref_categories
        book_author_ids = {a.pk for a in book.authors.all()}
        author_match = bool(book_author_ids & set(pref_authors.keys()))

        if cat_match:
            score += 3.0
            reason = f"Matches your interest in {book.category.name}"
        if author_match:
            score += 2.5
            if not cat_match:
                reason = "By an author you read or favorited"
        if top_language and book.language == top_language:
            score += 1.0
        if top_source and book.source_type == top_source:
            score += 1.0

        # Popularity & rating signal
        score += (book.views_count / max_views) * 1.5
        if book.avg_rating:
            score += (book.avg_rating / 5.0) * 1.5

        # Slight de-prioritization of books already actively being read so fresh picks surface first
        if book.pk in in_progress_ids:
            score -= 1.2

        scored.append({"book": book, "score": round(score, 2), "reason": reason})

    scored.sort(key=lambda item: (item["score"], item["book"].views_count), reverse=True)
    return scored[:limit]


def get_similar_books(book: Book, limit: int = 4) -> list[Book]:
    """Return similar books scored by shared category, shared authors, and language."""
    author_ids = set(book.authors.values_list("id", flat=True))
    candidates = list(
        Book.objects.exclude(pk=book.pk)
        .filter(
            Q(category_id=book.category_id)
            | Q(authors__id__in=author_ids)
            | Q(language=book.language)
        )
        .select_related("category")
        .prefetch_related("authors")
        .annotate(avg_rating=Avg("reviews__rating"))
        .distinct()
    )

    scored = []
    for cand in candidates:
        score = 0.0
        if cand.category_id == book.category_id:
            score += 3.0
        cand_authors = {a.pk for a in cand.authors.all()}
        shared_authors = len(cand_authors & author_ids)
        if shared_authors:
            score += 2.5 * shared_authors
        if cand.language == book.language:
            score += 1.0
        scored.append((score, cand.views_count, cand))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [row[2] for row in scored[:limit]]
