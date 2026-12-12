from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.permissions import role_required
from apps.bookshelf.models import ShelfItem
from apps.catalog.models import Book, Category
from apps.circulation.models import BookCopy, Borrowing
from apps.core.translations import DEFAULT_LANGUAGE, translate_category_name
from apps.reader.models import ReadingProgress, ReadingSession

User = get_user_model()


@login_required
def student_analytics_view(request):
    user = request.user
    today = timezone.localdate()

    progress_qs = (
        ReadingProgress.objects.filter(user=user)
        .select_related("book", "book__category")
        .order_by("-last_read_at")
    )
    completed_count = progress_qs.filter(is_completed=True).count()
    in_progress_count = progress_qs.filter(is_completed=False).count()
    total_pages_read = progress_qs.aggregate(total=Sum("current_page"))["total"] or 0
    total_minutes = (
        ReadingSession.objects.filter(user=user).aggregate(total=Sum("duration_minutes"))["total"]
        or 0
    )

    goal_target = max(1, user.reading_goal_books or 12)
    goal_percent = min(100, round((completed_count / goal_target) * 100))

    # Chart 1: Last 7 days reading activity (pages & minutes per day)
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    start_dt = timezone.now() - timedelta(days=7)
    daily_rows = (
        ReadingSession.objects.filter(user=user, started_at__gte=start_dt)
        .annotate(day=TruncDate("started_at"))
        .values("day")
        .annotate(minutes=Sum("duration_minutes"), pages=Sum("pages_read"))
    )
    daily_map = {row["day"]: row for row in daily_rows}
    activity_chart = {
        "labels": [d.strftime("%b %d") for d in days],
        "minutes": [int((daily_map.get(d) or {}).get("minutes") or 0) for d in days],
        "pages": [int((daily_map.get(d) or {}).get("pages") or 0) for d in days],
    }
    has_activity_data = any(activity_chart["minutes"]) or any(activity_chart["pages"])

    # Chart 2: Books by category across shelf & reading history
    book_ids = set(progress_qs.values_list("book_id", flat=True)) | set(
        ShelfItem.objects.filter(user=user).values_list("book_id", flat=True)
    )
    cat_rows = (
        Category.objects.filter(books__id__in=book_ids)
        .annotate(cnt=Count("books", filter=Q(books__id__in=book_ids), distinct=True))
        .order_by("-cnt", "name")
    )
    lang = request.session.get("librora_lang", DEFAULT_LANGUAGE)
    category_chart = {
        "labels": [translate_category_name(c.slug, c.name, lang) for c in cat_rows],
        "counts": [c.cnt for c in cat_rows],
    }

    context = {
        "completed_count": completed_count,
        "in_progress_count": in_progress_count,
        "total_pages_read": total_pages_read,
        "total_minutes": total_minutes,
        "goal_target": goal_target,
        "goal_percent": goal_percent,
        "progress_list": list(progress_qs),
        "activity_chart_data": activity_chart,
        "has_activity_data": has_activity_data,
        "category_chart_data": category_chart,
        "has_category_data": bool(category_chart["counts"]),
    }
    return render(request, "analytics/student_analytics.html", context)


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def system_analytics_view(request):
    now = timezone.now()
    total_users = User.objects.count()
    active_reader_ids = set(
        ReadingProgress.objects.values_list("user_id", flat=True).distinct()
    ) | set(ReadingSession.objects.values_list("user_id", flat=True).distinct())
    active_readers_count = len(active_reader_ids)

    total_books = Book.objects.count()
    total_copies = BookCopy.objects.count()
    active_borrowings_qs = Borrowing.objects.filter(
        status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE]
    )
    active_borrowings_count = active_borrowings_qs.count()
    overdue_borrowings_count = active_borrowings_qs.filter(
        Q(status=Borrowing.Status.OVERDUE) | Q(due_date__lt=now)
    ).count()
    total_completed_reads = ReadingProgress.objects.filter(is_completed=True).count()

    # Chart 1: Top 6 popular books (views + borrowings)
    top_books = list(
        Book.objects.annotate(borrow_count=Count("copies__borrowings", distinct=True))
        .order_by("-views_count", "-borrow_count", "title")[:6]
    )
    popular_chart = {
        "labels": [
            (b.title[:26] + "...") if len(b.title) > 28 else b.title for b in top_books
        ],
        "views": [b.views_count for b in top_books],
        "borrowings": [b.borrow_count for b in top_books],
    }

    # Chart 2: Books & borrowings by Category
    cat_stats = list(
        Category.objects.annotate(
            book_count=Count("books", distinct=True),
            borrow_count=Count("books__copies__borrowings", distinct=True),
        ).order_by("-book_count", "name")
    )
    lang = request.session.get("librora_lang", DEFAULT_LANGUAGE)
    category_dist_chart = {
        "labels": [translate_category_name(c.slug, c.name, lang) for c in cat_stats],
        "books": [c.book_count for c in cat_stats],
        "borrowings": [c.borrow_count for c in cat_stats],
    }

    # Chart 3: Monthly borrowing volume (last 6 months via TruncMonth)
    six_months_ago = now - timedelta(days=180)
    monthly_rows = list(
        Borrowing.objects.filter(borrowed_at__gte=six_months_ago)
        .annotate(month=TruncMonth("borrowed_at"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )
    monthly_chart = {
        "labels": [row["month"].strftime("%b %Y") for row in monthly_rows if row["month"]],
        "counts": [row["count"] for row in monthly_rows if row["month"]],
    }

    context = {
        "total_users": total_users,
        "active_readers_count": active_readers_count,
        "total_books": total_books,
        "total_copies": total_copies,
        "active_borrowings_count": active_borrowings_count,
        "overdue_borrowings_count": overdue_borrowings_count,
        "total_completed_reads": total_completed_reads,
        "popular_chart_data": popular_chart,
        "category_dist_chart_data": category_dist_chart,
        "monthly_chart_data": monthly_chart,
        "has_popular_data": any(popular_chart["views"]) or any(popular_chart["borrowings"]),
        "has_category_dist_data": any(category_dist_chart["books"]),
        "has_monthly_data": any(monthly_chart["counts"]),
    }
    return render(request, "analytics/system_analytics.html", context)
