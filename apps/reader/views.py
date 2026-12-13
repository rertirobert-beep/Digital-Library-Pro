import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.annotations.models import Bookmark, Highlight, Note
from apps.catalog.models import Book
from apps.core.billing import user_has_book_access
from apps.core.translations import DEFAULT_LANGUAGE, get_translations
from apps.reader.models import ReadingProgress, ReadingSession


def _parse_json_payload(request) -> dict:
    if request.content_type and "application/json" in request.content_type:
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST.dict()


@login_required
def read_book_view(request, slug: str):
    book = get_object_or_404(
        Book.objects.select_related("category").prefetch_related("authors"),
        slug=slug,
    )
    if not book.pdf_file:
        raise Http404("This book does not have a digital PDF edition.")

    if not user_has_book_access(request.user, book, session=request.session):
        lang_code = request.session.get("librora_lang", DEFAULT_LANGUAGE)
        _, labels = get_translations(lang_code)
        messages.warning(request, labels["pay_locked_notice"])
        return redirect("catalog:detail", slug=book.slug)

    default_total = max(1, book.pages_count or 1)
    progress, _ = ReadingProgress.objects.get_or_create(
        user=request.user,
        book=book,
        defaults={
            "current_page": 1,
            "total_pages": default_total,
            "progress_percent": round(100.0 / default_total, 2),
            "is_completed": default_total == 1,
        },
    )

    initial_page = progress.current_page
    page_param = request.GET.get("page", "").strip()
    if page_param.isdigit() and len(page_param) <= 6:
        requested_page = int(page_param)
        if 1 <= requested_page <= 50000:
            initial_page = min(requested_page, max(progress.total_pages, default_total))

    bookmarks = list(
        Bookmark.objects.filter(user=request.user, book=book).order_by("page_number")
    )
    notes = list(
        Note.objects.filter(user=request.user, book=book).order_by("-updated_at")
    )
    highlights = list(
        Highlight.objects.filter(user=request.user, book=book).order_by("-created_at")
    )

    context = {
        "book": book,
        "progress": progress,
        "initial_page": initial_page,
        "bookmarks": bookmarks,
        "notes": notes,
        "highlights": highlights,
    }
    return render(request, "reader/pdf_reader.html", context)


@login_required
def stream_pdf_view(request, slug: str):
    book = get_object_or_404(Book, slug=slug)
    if not book.pdf_file:
        raise Http404("PDF file is not available for this book.")

    if not user_has_book_access(request.user, book, session=request.session):
        return HttpResponseForbidden("LIBRORA PRO subscription or book purchase required.")

    try:
        media_root = Path(settings.MEDIA_ROOT).resolve()
        resolved_path = Path(book.pdf_file.path).resolve()
        if not resolved_path.is_relative_to(media_root):
            raise Http404("Invalid PDF storage path.")
        file_handle = book.pdf_file.open("rb")
    except (FileNotFoundError, OSError, ValueError):
        raise Http404("PDF file could not be located on storage.")

    safe_filename = re.sub(r"[^A-Za-z0-9._-]", "_", Path(book.pdf_file.name).name) or "document.pdf"
    response = FileResponse(file_handle, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{safe_filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
def save_progress_api(request, slug: str):
    book = get_object_or_404(Book, slug=slug)
    if not user_has_book_access(request.user, book, session=request.session):
        return JsonResponse(
            {"error": "LIBRORA PRO subscription or book purchase required."},
            status=403,
        )
    payload = _parse_json_payload(request)

    try:
        raw_page = int(payload.get("current_page", 1))
        raw_total = int(payload.get("total_pages", book.pages_count or 1))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid page numbers."}, status=400)

    if raw_page < 1 or raw_total < 1 or raw_page > 50000 or raw_total > 50000:
        return JsonResponse({"error": "Page numbers must be between 1 and 50000."}, status=400)

    total_pages = max(1, min(raw_total, 50000))
    current_page = max(1, min(raw_page, total_pages))
    progress_percent = round((current_page / total_pages) * 100.0, 2)
    is_completed = current_page >= total_pages

    progress, _ = ReadingProgress.objects.get_or_create(
        user=request.user,
        book=book,
        defaults={
            "current_page": current_page,
            "total_pages": total_pages,
            "progress_percent": progress_percent,
            "is_completed": is_completed,
        },
    )

    pages_delta = abs(current_page - progress.current_page)
    progress.current_page = current_page
    progress.total_pages = total_pages
    progress.progress_percent = progress_percent
    progress.is_completed = is_completed
    progress.last_read_at = timezone.now()
    progress.save()

    try:
        duration_seconds = int(payload.get("duration_seconds", 0) or 0)
    except (TypeError, ValueError):
        duration_seconds = 0
    duration_seconds = max(0, min(duration_seconds, 86400))

    if duration_seconds >= 15:
        duration_minutes = max(1, round(duration_seconds / 60))
        ReadingSession.objects.create(
            user=request.user,
            book=book,
            started_at=timezone.now(),
            duration_minutes=duration_minutes,
            pages_read=max(1, pages_delta),
        )

    return JsonResponse(
        {
            "status": "ok",
            "current_page": progress.current_page,
            "total_pages": progress.total_pages,
            "progress_percent": progress.progress_percent,
            "is_completed": progress.is_completed,
        }
    )
