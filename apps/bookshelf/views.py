from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.bookshelf.models import Collection, CollectionBook, ShelfItem
from apps.catalog.models import Book
from apps.notifications.services import create_notification
from apps.reader.models import ReadingProgress

READING_STATUSES = {
    ShelfItem.Status.READING,
    ShelfItem.Status.COMPLETED,
    ShelfItem.Status.WANT_TO_READ,
}


def _safe_redirect(request, fallback_url: str):
    next_url = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect(fallback_url)


@login_required
def bookshelf_index_view(request):
    tab = request.GET.get("tab", "favorites").strip().lower()
    valid_tabs = {"favorites", "reading", "completed", "want_to_read", "recent", "collections"}
    if tab not in valid_tabs:
        tab = "favorites"

    shelf_qs = ShelfItem.objects.filter(user=request.user).select_related(
        "book", "book__category"
    ).prefetch_related("book__authors")

    favorites = list(shelf_qs.filter(status=ShelfItem.Status.FAVORITE))
    reading = list(shelf_qs.filter(status=ShelfItem.Status.READING))
    completed = list(shelf_qs.filter(status=ShelfItem.Status.COMPLETED))
    want_to_read = list(shelf_qs.filter(status=ShelfItem.Status.WANT_TO_READ))
    recently_opened = list(
        ReadingProgress.objects.filter(user=request.user)
        .select_related("book", "book__category")
        .prefetch_related("book__authors")
        .order_by("-last_read_at")[:12]
    )
    collections = list(
        Collection.objects.filter(user=request.user)
        .annotate(book_count=Count("collection_books"))
        .order_by("-created_at")
    )

    context = {
        "active_tab": tab,
        "favorites": favorites,
        "reading": reading,
        "completed": completed,
        "want_to_read": want_to_read,
        "recently_opened": recently_opened,
        "collections": collections,
    }
    return render(request, "bookshelf/index.html", context)


@login_required
@require_POST
def toggle_favorite_view(request, slug: str):
    book = get_object_or_404(Book, slug=slug)
    existing = ShelfItem.objects.filter(
        user=request.user,
        book=book,
        status=ShelfItem.Status.FAVORITE,
    ).first()

    if existing:
        existing.delete()
        messages.info(request, f"Removed '{book.title}' from Favorites.")
    else:
        ShelfItem.objects.create(
            user=request.user,
            book=book,
            status=ShelfItem.Status.FAVORITE,
        )
        create_notification(
            user=request.user,
            notif_type="BOOKSHELF",
            title="Added to Favorites",
            message=f"You saved '{book.title}' to your Favorites shelf.",
            link=reverse("catalog:detail", kwargs={"slug": book.slug}),
        )
        messages.success(request, f"Added '{book.title}' to Favorites.")

    return _safe_redirect(request, reverse("catalog:detail", kwargs={"slug": book.slug}))


@login_required
@require_POST
def set_status_view(request, slug: str):
    book = get_object_or_404(Book, slug=slug)
    new_status = (request.POST.get("status") or "").strip().upper()

    if new_status != "REMOVE" and new_status not in READING_STATUSES:
        messages.error(request, "Invalid bookshelf status selected.")
        return _safe_redirect(request, reverse("catalog:detail", kwargs={"slug": book.slug}))

    # Clear prior reading status while strictly preserving FAVORITE
    ShelfItem.objects.filter(
        user=request.user,
        book=book,
        status__in=READING_STATUSES,
    ).delete()

    if new_status == "REMOVE":
        messages.info(request, f"Removed '{book.title}' from your reading shelf.")
    else:
        ShelfItem.objects.create(user=request.user, book=book, status=new_status)
        label = dict(ShelfItem.Status.choices).get(new_status, new_status)
        messages.success(request, f"Marked '{book.title}' as {label}.")

    return _safe_redirect(request, reverse("catalog:detail", kwargs={"slug": book.slug}))


@login_required
@require_POST
def collection_create_view(request):
    name = (request.POST.get("name") or "").strip()[:120]
    description = (request.POST.get("description") or "").strip()

    if not name:
        messages.error(request, "Collection name is required.")
        return _safe_redirect(request, f"{reverse('bookshelf:index')}?tab=collections")

    if Collection.objects.filter(user=request.user, name__iexact=name).exists():
        messages.error(request, f"You already have a collection named '{name}'.")
        return _safe_redirect(request, f"{reverse('bookshelf:index')}?tab=collections")

    try:
        Collection.objects.create(user=request.user, name=name, description=description)
        messages.success(request, f"Collection '{name}' created.")
    except IntegrityError:
        messages.error(request, f"You already have a collection named '{name}'.")

    return _safe_redirect(request, f"{reverse('bookshelf:index')}?tab=collections")


@login_required
def collection_detail_view(request, pk: int):
    collection = get_object_or_404(Collection, pk=pk, user=request.user)
    entries = list(
        CollectionBook.objects.filter(collection=collection)
        .select_related("book", "book__category")
        .prefetch_related("book__authors")
        .order_by("-added_at")
    )
    return render(
        request,
        "bookshelf/collection_detail.html",
        {"collection": collection, "entries": entries},
    )


@login_required
@require_POST
def collection_delete_view(request, pk: int):
    collection = get_object_or_404(Collection, pk=pk, user=request.user)
    name = collection.name
    collection.delete()
    messages.info(request, f"Collection '{name}' deleted.")
    return redirect(f"{reverse('bookshelf:index')}?tab=collections")


@login_required
@require_POST
def collection_add_book_view(request):
    col_id = request.POST.get("collection_id", "").strip()
    book_slug = request.POST.get("book_slug", "").strip()

    if not col_id.isdigit() or not book_slug:
        messages.error(request, "Please select a valid collection.")
        return _safe_redirect(request, reverse("bookshelf:index"))

    collection = get_object_or_404(Collection, pk=int(col_id), user=request.user)
    book = get_object_or_404(Book, slug=book_slug)
    _, created = CollectionBook.objects.get_or_create(collection=collection, book=book)
    if created:
        messages.success(request, f"Added '{book.title}' to '{collection.name}'.")
    else:
        messages.info(request, f"'{book.title}' is already in '{collection.name}'.")

    return _safe_redirect(request, reverse("catalog:detail", kwargs={"slug": book.slug}))


@login_required
@require_POST
def collection_remove_book_view(request, pk: int, book_id: int):
    collection = get_object_or_404(Collection, pk=pk, user=request.user)
    deleted, _ = CollectionBook.objects.filter(collection=collection, book_id=book_id).delete()
    if deleted:
        messages.info(request, "Book removed from collection.")
    return redirect("bookshelf:collection_detail", pk=collection.pk)
