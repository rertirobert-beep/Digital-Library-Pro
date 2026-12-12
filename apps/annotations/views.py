import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.annotations.models import Bookmark, Highlight, Note
from apps.catalog.models import Book

ALLOWED_HIGHLIGHT_COLORS = {"yellow", "green", "blue", "pink"}


def _is_json_request(request) -> bool:
    return bool(
        (request.content_type and "application/json" in request.content_type)
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


def _parse_payload(request) -> dict:
    if request.content_type and "application/json" in request.content_type:
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST.dict()


def _resolve_book(payload: dict) -> Book | None:
    slug = (payload.get("book_slug") or "").strip()
    if slug:
        return Book.objects.filter(slug=slug).first()
    book_id = payload.get("book_id")
    if book_id and str(book_id).isdigit() and len(str(book_id)) <= 10:
        val = int(book_id)
        if 1 <= val <= 2_147_483_647:
            return Book.objects.filter(pk=val).first()
    return None


@login_required
def notes_list_view(request):
    q = request.GET.get("q", "").strip()
    book_slug = request.GET.get("book", "").strip()

    notes_qs = Note.objects.filter(user=request.user).select_related("book")
    bookmarks_qs = Bookmark.objects.filter(user=request.user).select_related("book")
    highlights_qs = Highlight.objects.filter(user=request.user).select_related("book")

    if book_slug:
        notes_qs = notes_qs.filter(book__slug=book_slug)
        bookmarks_qs = bookmarks_qs.filter(book__slug=book_slug)
        highlights_qs = highlights_qs.filter(book__slug=book_slug)

    if q:
        notes_qs = notes_qs.filter(
            Q(title__icontains=q) | Q(content__icontains=q) | Q(book__title__icontains=q)
        )
        bookmarks_qs = bookmarks_qs.filter(
            Q(label__icontains=q) | Q(book__title__icontains=q)
        )
        highlights_qs = highlights_qs.filter(
            Q(selected_text__icontains=q)
            | Q(note_text__icontains=q)
            | Q(book__title__icontains=q)
        )

    user_book_ids = set(
        list(Note.objects.filter(user=request.user).values_list("book_id", flat=True))
        + list(Bookmark.objects.filter(user=request.user).values_list("book_id", flat=True))
        + list(Highlight.objects.filter(user=request.user).values_list("book_id", flat=True))
    )
    annotated_books = Book.objects.filter(pk__in=user_book_ids).order_by("title")

    context = {
        "notes": notes_qs,
        "bookmarks": bookmarks_qs,
        "highlights": highlights_qs,
        "annotated_books": annotated_books,
        "q": q,
        "selected_book": book_slug,
    }
    return render(request, "annotations/notes_list.html", context)


@login_required
@require_POST
def toggle_bookmark_api(request):
    payload = _parse_payload(request)
    book = _resolve_book(payload)
    if book is None:
        return JsonResponse({"error": "Book not found."}, status=404)

    try:
        page_number = int(payload.get("page_number", 0))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid page_number."}, status=400)
    if page_number < 1 or page_number > 50000:
        return JsonResponse({"error": "page_number must be between 1 and 50000."}, status=400)

    label = (payload.get("label") or "").strip()[:160]
    existing = Bookmark.objects.filter(
        user=request.user, book=book, page_number=page_number
    ).first()

    if existing:
        existing_id = existing.pk
        existing.delete()
        return JsonResponse(
            {
                "status": "removed",
                "bookmarked": False,
                "id": existing_id,
                "page_number": page_number,
            }
        )

    bm = Bookmark.objects.create(
        user=request.user,
        book=book,
        page_number=page_number,
        label=label or f"Page {page_number}",
    )
    return JsonResponse(
        {
            "status": "created",
            "bookmarked": True,
            "bookmark": {
                "id": bm.pk,
                "page_number": bm.page_number,
                "label": bm.label,
                "created_at": bm.created_at.strftime("%b %d, %Y"),
            },
        },
        status=201,
    )


@login_required
@require_POST
def create_note_api(request):
    payload = _parse_payload(request)
    book = _resolve_book(payload)
    if book is None:
        return JsonResponse({"error": "Book not found."}, status=404)

    title = (payload.get("title") or "").strip()[:200]
    content = (payload.get("content") or "").strip()[:10000]
    if not title or not content:
        return JsonResponse({"error": "Both title and content are required."}, status=400)

    page_raw = payload.get("page_number")
    page_number = None
    if page_raw not in (None, ""):
        try:
            page_number = int(page_raw)
            if page_number < 1:
                return JsonResponse({"error": "page_number must be >= 1."}, status=400)
        except (TypeError, ValueError):
            return JsonResponse({"error": "Invalid page_number."}, status=400)

    note = Note.objects.create(
        user=request.user,
        book=book,
        page_number=page_number,
        title=title,
        content=content,
    )
    return JsonResponse(
        {
            "status": "created",
            "note": {
                "id": note.pk,
                "title": note.title,
                "content": note.content,
                "page_number": note.page_number,
                "updated_at": note.updated_at.strftime("%b %d, %Y"),
            },
        },
        status=201,
    )


@login_required
@require_POST
def update_note_api(request, pk: int):
    note = get_object_or_404(Note, pk=pk, user=request.user)
    payload = _parse_payload(request)

    title = (payload.get("title") or "").strip()[:200]
    content = (payload.get("content") or "").strip()[:10000]
    if not title or not content:
        if _is_json_request(request):
            return JsonResponse({"error": "Both title and content are required."}, status=400)
        messages.error(request, "Note title and content cannot be empty.")
        return redirect("annotations:notes_list")

    page_raw = payload.get("page_number")
    if page_raw not in (None, ""):
        try:
            p_num = int(page_raw)
            if p_num >= 1:
                note.page_number = p_num
        except (TypeError, ValueError):
            pass

    note.title = title
    note.content = content
    note.save()

    if _is_json_request(request):
        return JsonResponse(
            {
                "status": "updated",
                "note": {
                    "id": note.pk,
                    "title": note.title,
                    "content": note.content,
                    "page_number": note.page_number,
                    "updated_at": note.updated_at.strftime("%b %d, %Y"),
                },
            }
        )
    messages.success(request, "Note updated.")
    return redirect("annotations:notes_list")


@login_required
@require_POST
def delete_note_api(request, pk: int):
    note = get_object_or_404(Note, pk=pk, user=request.user)
    note.delete()

    if _is_json_request(request):
        return JsonResponse({"status": "deleted", "id": pk})
    messages.info(request, "Note deleted.")
    return redirect("annotations:notes_list")


@login_required
@require_POST
def create_highlight_api(request):
    payload = _parse_payload(request)
    book = _resolve_book(payload)
    if book is None:
        return JsonResponse({"error": "Book not found."}, status=404)

    try:
        page_number = int(payload.get("page_number", 0))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid page_number."}, status=400)
    if page_number < 1 or page_number > 50000:
        return JsonResponse({"error": "page_number must be between 1 and 50000."}, status=400)

    selected_text = (payload.get("selected_text") or "").strip()[:2000]
    if not selected_text:
        return JsonResponse({"error": "Selected text is required."}, status=400)

    color = (payload.get("color") or "yellow").strip().lower()
    if color not in ALLOWED_HIGHLIGHT_COLORS:
        color = "yellow"
    note_text = (payload.get("note_text") or "").strip()[:2000]

    hl = Highlight.objects.create(
        user=request.user,
        book=book,
        page_number=page_number,
        selected_text=selected_text,
        color=color,
        note_text=note_text,
    )
    return JsonResponse(
        {
            "status": "created",
            "highlight": {
                "id": hl.pk,
                "page_number": hl.page_number,
                "selected_text": hl.selected_text,
                "color": hl.color,
                "note_text": hl.note_text,
                "created_at": hl.created_at.strftime("%b %d, %Y"),
            },
        },
        status=201,
    )


@login_required
@require_POST
def delete_highlight_api(request, pk: int):
    hl = get_object_or_404(Highlight, pk=pk, user=request.user)
    hl.delete()

    if _is_json_request(request):
        return JsonResponse({"status": "deleted", "id": pk})
    messages.info(request, "Highlight removed.")
    return redirect("annotations:notes_list")
