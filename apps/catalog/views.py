from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.bookshelf.models import Collection, ShelfItem
from apps.catalog.forms import ReviewForm
from apps.catalog.models import Book, Category, Review
from apps.circulation.models import BookCopy, Borrowing, Reservation
from apps.core.billing import PRO_MONTHLY_PRICE_KZT, user_has_book_access, user_has_pro
from apps.core.models import ActivityLog
from apps.reader.models import ReadingProgress
from apps.recommendations.engine import get_similar_books


def _build_detail_context(request, book: Book, review_form: ReviewForm | None = None):
    copies_stats = book.copies.aggregate(
        total=Count("id"),
        available=Count("id", filter=Q(status=BookCopy.Status.AVAILABLE)),
    )
    reviews_qs = book.reviews.select_related("user").order_by("-created_at")
    rating_stats = reviews_qs.aggregate(
        avg_rating=Avg("rating"),
        reviews_count=Count("id"),
    )
    if request.user.is_authenticated:
        user_review = reviews_qs.filter(user=request.user).first()
        user_progress = ReadingProgress.objects.filter(user=request.user, book=book).first()
        user_shelf_statuses = set(
            ShelfItem.objects.filter(user=request.user, book=book).values_list("status", flat=True)
        )
        is_favorited = ShelfItem.Status.FAVORITE in user_shelf_statuses
        current_shelf_status = next(
            (
                s
                for s in (
                    ShelfItem.Status.READING,
                    ShelfItem.Status.COMPLETED,
                    ShelfItem.Status.WANT_TO_READ,
                )
                if s in user_shelf_statuses
            ),
            "",
        )
        user_collections = list(Collection.objects.filter(user=request.user).order_by("name"))
        user_active_reservation = Reservation.objects.filter(
            user=request.user,
            book=book,
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
        ).first()
        user_active_borrowing = Borrowing.objects.filter(
            user=request.user,
            copy__book=book,
            status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE],
        ).first()
    else:
        user_review = None
        user_progress = None
        is_favorited = False
        current_shelf_status = ""
        user_collections = []
        user_active_reservation = None
        user_active_borrowing = None

    if review_form is None:
        review_form = ReviewForm(instance=user_review)

    similar_books = get_similar_books(book, limit=4)

    return {
        "book": book,
        "total_copies_count": copies_stats["total"] or 0,
        "available_copies_count": copies_stats["available"] or 0,
        "avg_rating": rating_stats["avg_rating"],
        "reviews_count": rating_stats["reviews_count"] or 0,
        "reviews": reviews_qs,
        "user_review": user_review,
        "user_progress": user_progress,
        "is_favorited": is_favorited,
        "current_shelf_status": current_shelf_status,
        "user_collections": user_collections,
        "user_active_reservation": user_active_reservation,
        "user_active_borrowing": user_active_borrowing,
        "review_form": review_form,
        "similar_books": similar_books,
        "has_book_access": user_has_book_access(request.user, book, session=request.session),
        "has_pro_sub": user_has_pro(request.user, session=request.session),
        "pro_price_kzt": PRO_MONTHLY_PRICE_KZT,
    }


def book_list_view(request):
    q = request.GET.get("q", "").strip()[:200]
    category_slug = request.GET.get("category", "").strip()
    language = request.GET.get("language", "").strip()
    source_type = request.GET.get("source_type", "").strip()
    year = request.GET.get("year", "").strip()
    available = request.GET.get("available", "").strip()
    sort = request.GET.get("sort", "newest").strip() or "newest"

    books_qs = (
        Book.objects.select_related("category")
        .prefetch_related("authors")
        .annotate(
            avg_rating=Avg("reviews__rating"),
            reviews_count=Count("reviews", distinct=True),
            available_copies_count=Count(
                "copies",
                filter=Q(copies__status=BookCopy.Status.AVAILABLE),
                distinct=True,
            ),
        )
    )

    active_filters = []

    if q:
        books_qs = books_qs.filter(
            Q(title__icontains=q)
            | Q(authors__full_name__icontains=q)
            | Q(isbn__icontains=q)
            | Q(subject__icontains=q)
            | Q(description__icontains=q)
            | Q(publisher__icontains=q)
        ).distinct()
        active_filters.append({"param": "q", "label": f'Search: "{q}"'})

    valid_categories = list(
        Category.objects.annotate(book_count=Count("books")).order_by("name")
    )
    if category_slug:
        books_qs = books_qs.filter(category__slug=category_slug)
        matched_cat = next((c for c in valid_categories if c.slug == category_slug), None)
        active_filters.append(
            {
                "param": "category",
                "label": f"Category: {matched_cat.name if matched_cat else category_slug}",
            }
        )

    valid_languages = dict(Book.Language.choices)
    if language in valid_languages:
        books_qs = books_qs.filter(language=language)
        active_filters.append(
            {"param": "language", "label": f"Language: {valid_languages[language]}"}
        )
    else:
        language = ""

    valid_sources = dict(Book.SourceType.choices)
    if source_type in valid_sources:
        books_qs = books_qs.filter(source_type=source_type)
        active_filters.append(
            {"param": "source_type", "label": f"Source: {valid_sources[source_type]}"}
        )
    else:
        source_type = ""

    if year.isdigit() and len(year) <= 4 and 1000 <= int(year) <= 2100:
        books_qs = books_qs.filter(publication_year=int(year))
        active_filters.append({"param": "year", "label": f"Year: {year}"})
    else:
        year = ""

    if available == "1":
        books_qs = books_qs.filter(
            Q(is_available=True) | Q(available_copies_count__gt=0)
        )
        active_filters.append({"param": "available", "label": "Available Only"})
    else:
        available = ""

    sort_map = {
        "newest": ("-created_at", "title"),
        "popular": ("-views_count", "title"),
        "rating": (F("avg_rating").desc(nulls_last=True), "-reviews_count", "title"),
        "title": ("title",),
    }
    if sort not in sort_map:
        sort = "newest"
    books_qs = books_qs.order_by(*sort_map[sort])

    paginator = Paginator(books_qs, 8)
    page_obj = paginator.get_page(request.GET.get("page"))

    available_years = list(
        Book.objects.exclude(publication_year__isnull=True)
        .values_list("publication_year", flat=True)
        .distinct()
        .order_by("-publication_year")
    )

    context = {
        "page_obj": page_obj,
        "books": page_obj.object_list,
        "total_results": paginator.count,
        "categories": valid_categories,
        "available_years": available_years,
        "language_choices": Book.Language.choices,
        "source_type_choices": Book.SourceType.choices,
        "active_filters": active_filters,
        "filters": {
            "q": q,
            "category": category_slug,
            "language": language,
            "source_type": source_type,
            "year": year,
            "available": available,
            "sort": sort,
        },
    }
    return render(request, "catalog/book_list.html", context)


def book_detail_view(request, slug: str):
    book = get_object_or_404(
        Book.objects.select_related("category").prefetch_related("authors"),
        slug=slug,
    )
    Book.objects.filter(pk=book.pk).update(views_count=F("views_count") + 1)
    book.refresh_from_db(fields=["views_count"])

    context = _build_detail_context(request, book)
    return render(request, "catalog/book_detail.html", context)


@login_required
@require_POST
def submit_review_view(request, slug: str):
    book = get_object_or_404(
        Book.objects.select_related("category").prefetch_related("authors"),
        slug=slug,
    )
    existing_review = Review.objects.filter(book=book, user=request.user).first()
    form = ReviewForm(request.POST, instance=existing_review)

    if form.is_valid():
        review = form.save(commit=False)
        review.book = book
        review.user = request.user
        review.save()

        ActivityLog.objects.create(
            user=request.user,
            action="REVIEW_UPDATED" if existing_review else "REVIEW_POSTED",
            target_model="Book",
            target_id=str(book.pk),
            details=f"Rated '{book.title}' {review.rating}/5.",
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        if existing_review:
            messages.success(request, "Your review has been updated.")
        else:
            messages.success(request, "Your review has been published.")
        return redirect("catalog:detail", slug=book.slug)

    messages.error(request, "Please provide a valid rating between 1 and 5.")
    context = _build_detail_context(request, book, review_form=form)
    return render(request, "catalog/book_detail.html", context, status=400)
