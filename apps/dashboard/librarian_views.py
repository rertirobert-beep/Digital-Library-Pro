from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import role_required
from apps.catalog.models import Author, Book, Category, Review
from apps.circulation.models import BookCopy, Borrowing, Reservation
from apps.core.models import LibrarySetting
from apps.core.services import log_activity
from apps.dashboard.forms import AuthorForm, BookCopyForm, BookManageForm, CategoryForm
from apps.notifications.services import create_notification

User = get_user_model()


def _default_loan_days() -> int:
    setting = LibrarySetting.objects.filter(key="loan_period_days").first()
    if setting and setting.value.strip().isdigit():
        return max(1, min(90, int(setting.value.strip())))
    return 14


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_overview_view(request):
    now = timezone.now()
    active_borrowings_qs = Borrowing.objects.filter(
        status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE]
    )
    overdue_count = active_borrowings_qs.filter(
        Q(status=Borrowing.Status.OVERDUE) | Q(due_date__lt=now)
    ).count()

    context = {
        "now": now,
        "total_books": Book.objects.count(),
        "total_copies": BookCopy.objects.count(),
        "available_copies": BookCopy.objects.filter(status=BookCopy.Status.AVAILABLE).count(),
        "active_borrowings": active_borrowings_qs.count(),
        "overdue_borrowings": overdue_count,
        "pending_reservations": Reservation.objects.filter(
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED]
        ).count(),
        "recent_borrowings": Borrowing.objects.select_related("user", "copy", "copy__book")[:6],
        "recent_reservations": Reservation.objects.select_related("user", "book", "copy")[:6],
    }
    return render(request, "dashboard/librarian_workspace.html", context)


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_books_view(request):
    q = request.GET.get("q", "").strip()
    books_qs = (
        Book.objects.select_related("category")
        .prefetch_related("authors")
        .annotate(
            copies_total=Count("copies", distinct=True),
            copies_available=Count(
                "copies", filter=Q(copies__status=BookCopy.Status.AVAILABLE), distinct=True
            ),
        )
        .order_by("-created_at", "title")
    )
    if q:
        books_qs = books_qs.filter(
            Q(title__icontains=q) | Q(isbn__icontains=q) | Q(authors__full_name__icontains=q)
        ).distinct()

    return render(request, "dashboard/librarian_books.html", {"books": books_qs, "q": q})


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_book_create_view(request):
    form = BookManageForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            book = form.save()
            log_activity(
                request,
                action="BOOK_CREATED",
                target_model="Book",
                target_id=str(book.pk),
                details=f"Created book '{book.title}'.",
            )
            messages.success(request, f"Book '{book.title}' created successfully.")
            return redirect("dashboard:librarian_books")
        return render(
            request,
            "dashboard/librarian_book_form.html",
            {"form": form, "mode": "create"},
            status=400,
        )

    return render(request, "dashboard/librarian_book_form.html", {"form": form, "mode": "create"})


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_book_edit_view(request, pk: int):
    book = get_object_or_404(Book, pk=pk)
    form = BookManageForm(request.POST or None, request.FILES or None, instance=book)
    if request.method == "POST":
        if form.is_valid():
            book = form.save()
            log_activity(
                request,
                action="BOOK_UPDATED",
                target_model="Book",
                target_id=str(book.pk),
                details=f"Updated book '{book.title}'.",
            )
            messages.success(request, f"Book '{book.title}' updated.")
            return redirect("dashboard:librarian_books")
        return render(
            request,
            "dashboard/librarian_book_form.html",
            {"form": form, "book": book, "mode": "edit"},
            status=400,
        )

    return render(
        request,
        "dashboard/librarian_book_form.html",
        {"form": form, "book": book, "mode": "edit"},
    )


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_book_delete_view(request, pk: int):
    book = get_object_or_404(Book, pk=pk)
    title = book.title
    book_id = str(book.pk)
    try:
        book.delete()
        log_activity(
            request,
            action="BOOK_DELETED",
            target_model="Book",
            target_id=book_id,
            details=f"Deleted book '{title}'.",
        )
        messages.info(request, f"Book '{title}' deleted.")
    except ProtectedError:
        messages.error(
            request,
            f"Cannot delete '{title}' because it has active physical borrowing records.",
        )
    return redirect("dashboard:librarian_books")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_taxonomy_view(request):
    categories = Category.objects.annotate(book_count=Count("books")).order_by("name")
    authors = Author.objects.annotate(book_count=Count("books")).order_by("full_name")
    return render(
        request,
        "dashboard/librarian_taxonomy.html",
        {
            "categories": categories,
            "authors": authors,
            "category_form": CategoryForm(),
            "author_form": AuthorForm(),
        },
    )


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_category_create_view(request):
    form = CategoryForm(request.POST)
    if form.is_valid():
        try:
            cat = form.save()
            log_activity(request, "CATEGORY_CREATED", "Category", str(cat.pk), f"Created category '{cat.name}'.")
            messages.success(request, f"Category '{cat.name}' created.")
        except IntegrityError:
            messages.error(request, "A category with this name already exists.")
    else:
        messages.error(request, "Could not create category. Check that the name is unique and valid.")
    return redirect("dashboard:librarian_taxonomy")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_category_delete_view(request, pk: int):
    cat = get_object_or_404(Category, pk=pk)
    name = cat.name
    try:
        cat.delete()
        log_activity(request, "CATEGORY_DELETED", "Category", str(pk), f"Deleted category '{name}'.")
        messages.info(request, f"Category '{name}' deleted.")
    except ProtectedError:
        messages.error(request, f"Cannot delete '{name}' while books are assigned to it.")
    return redirect("dashboard:librarian_taxonomy")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_author_create_view(request):
    form = AuthorForm(request.POST)
    if form.is_valid():
        author = form.save()
        log_activity(request, "AUTHOR_CREATED", "Author", str(author.pk), f"Created author '{author.full_name}'.")
        messages.success(request, f"Author '{author.full_name}' added.")
    else:
        messages.error(request, "Please provide a valid author name.")
    return redirect("dashboard:librarian_taxonomy")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_author_delete_view(request, pk: int):
    author = get_object_or_404(Author, pk=pk)
    name = author.full_name
    author.delete()
    log_activity(request, "AUTHOR_DELETED", "Author", str(pk), f"Deleted author '{name}'.")
    messages.info(request, f"Author '{name}' deleted.")
    return redirect("dashboard:librarian_taxonomy")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_copies_view(request):
    book_id = request.GET.get("book", "").strip()
    status_filter = request.GET.get("status", "").strip()

    copies_qs = BookCopy.objects.select_related("book").order_by("inventory_number")
    if book_id.isdigit():
        copies_qs = copies_qs.filter(book_id=int(book_id))
    if status_filter in dict(BookCopy.Status.choices):
        copies_qs = copies_qs.filter(status=status_filter)

    return render(
        request,
        "dashboard/librarian_copies.html",
        {
            "copies": copies_qs,
            "books": Book.objects.order_by("title"),
            "status_choices": BookCopy.Status.choices,
            "selected_book": book_id,
            "selected_status": status_filter,
            "copy_form": BookCopyForm(),
        },
    )


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_copy_create_view(request):
    form = BookCopyForm(request.POST)
    if form.is_valid():
        copy = form.save()
        log_activity(
            request,
            "COPY_CREATED",
            "BookCopy",
            copy.inventory_number,
            f"Added copy {copy.inventory_number} for '{copy.book.title}'.",
        )
        messages.success(request, f"Physical copy {copy.inventory_number} added.")
    else:
        messages.error(request, "Could not add copy. Ensure inventory number is unique.")
    return redirect("dashboard:librarian_copies")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_copy_status_view(request, pk: int):
    new_status = (request.POST.get("status") or "").strip().upper()
    if new_status not in {BookCopy.Status.AVAILABLE, BookCopy.Status.MAINTENANCE}:
        messages.error(request, "Status can only be toggled between Available and Maintenance.")
        return redirect("dashboard:librarian_copies")

    with transaction.atomic():
        copy = get_object_or_404(BookCopy.objects.select_for_update(), pk=pk)
        if copy.status in {BookCopy.Status.BORROWED, BookCopy.Status.RESERVED}:
            messages.error(
                request,
                f"Copy {copy.inventory_number} is currently {copy.get_status_display()} and cannot be changed manually.",
            )
            return redirect("dashboard:librarian_copies")
        copy.status = new_status
        copy.save(update_fields=["status"])
        log_activity(
            request,
            "COPY_STATUS_UPDATED",
            "BookCopy",
            copy.inventory_number,
            f"Set copy {copy.inventory_number} to {new_status}.",
        )
    messages.success(request, f"Copy {copy.inventory_number} marked as {copy.get_status_display()}.")
    return redirect("dashboard:librarian_copies")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_circulation_view(request):
    now = timezone.now()
    active_borrowings = (
        Borrowing.objects.filter(status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE])
        .select_related("user", "copy", "copy__book", "issued_by")
        .order_by("due_date")
    )
    open_reservations = (
        Reservation.objects.filter(
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED]
        )
        .select_related("user", "book", "copy")
        .order_by("reserved_at")
    )
    available_copies = (
        BookCopy.objects.filter(status=BookCopy.Status.AVAILABLE)
        .select_related("book")
        .order_by("book__title", "inventory_number")
    )
    borrowers = User.objects.filter(is_active=True).order_by("username")

    return render(
        request,
        "dashboard/librarian_circulation.html",
        {
            "now": now,
            "active_borrowings": active_borrowings,
            "open_reservations": open_reservations,
            "available_copies": available_copies,
            "borrowers": borrowers,
            "default_loan_days": _default_loan_days(),
        },
    )


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_issue_book_view(request):
    user_id = (request.POST.get("user_id") or "").strip()
    copy_id = (request.POST.get("copy_id") or "").strip()
    days_raw = (request.POST.get("loan_days") or "").strip()

    if not user_id.isdigit() or not copy_id.isdigit():
        messages.error(request, "Please select both a borrower and an available book copy.")
        return redirect("dashboard:librarian_circulation")

    loan_days = int(days_raw) if days_raw.isdigit() and 1 <= int(days_raw) <= 90 else _default_loan_days()
    borrower = get_object_or_404(User, pk=int(user_id), is_active=True)

    with transaction.atomic():
        copy = get_object_or_404(
            BookCopy.objects.select_for_update().select_related("book"),
            pk=int(copy_id),
        )
        if copy.status != BookCopy.Status.AVAILABLE:
            messages.error(
                request,
                f"Copy {copy.inventory_number} is no longer available (current status: {copy.get_status_display()}).",
            )
            return redirect("dashboard:librarian_circulation")

        due_date = timezone.now() + timedelta(days=loan_days)
        copy.status = BookCopy.Status.BORROWED
        copy.save(update_fields=["status"])

        borrowing = Borrowing.objects.create(
            user=borrower,
            copy=copy,
            issued_by=request.user,
            due_date=due_date,
            status=Borrowing.Status.ACTIVE,
        )
        create_notification(
            user=borrower,
            notif_type="BORROWING",
            title="Book Issued to You",
            message=(
                f"Copy {copy.inventory_number} of '{copy.book.title}' has been issued to you. "
                f"Due date: {due_date.strftime('%b %d, %Y')}."
            ),
            link=reverse("circulation:my_loans"),
        )
        log_activity(
            request,
            "BORROWING_ISSUED",
            "Borrowing",
            str(borrowing.pk),
            f"Issued {copy.inventory_number} ('{copy.book.title}') to {borrower.username}.",
        )

    messages.success(
        request,
        f"Issued {copy.inventory_number} ('{copy.book.title}') to {borrower.username}.",
    )
    return redirect("dashboard:librarian_circulation")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_return_book_view(request, pk: int):
    with transaction.atomic():
        borrowing = get_object_or_404(
            Borrowing.objects.select_for_update().select_related("user", "copy", "copy__book"),
            pk=pk,
        )
        if borrowing.status == Borrowing.Status.RETURNED:
            messages.info(request, "This borrowing has already been returned.")
            return redirect("dashboard:librarian_circulation")

        copy = BookCopy.objects.select_for_update().get(pk=borrowing.copy_id)
        borrowing.status = Borrowing.Status.RETURNED
        borrowing.returned_at = timezone.now()
        borrowing.save(update_fields=["status", "returned_at"])

        copy.status = BookCopy.Status.AVAILABLE
        copy.save(update_fields=["status"])

        create_notification(
            user=borrowing.user,
            notif_type="BORROWING",
            title="Book Returned",
            message=f"Thank you for returning copy {copy.inventory_number} of '{copy.book.title}'.",
            link=reverse("circulation:my_loans"),
        )
        log_activity(
            request,
            "BORROWING_RETURNED",
            "Borrowing",
            str(borrowing.pk),
            f"Returned {copy.inventory_number} ('{copy.book.title}') from {borrowing.user.username}.",
        )

    messages.success(request, f"Marked {copy.inventory_number} as returned and available.")
    return redirect("dashboard:librarian_circulation")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_fulfill_reservation_view(request, pk: int):
    loan_days = _default_loan_days()
    with transaction.atomic():
        reservation = get_object_or_404(
            Reservation.objects.select_for_update().select_related("user", "book", "copy"),
            pk=pk,
        )
        if reservation.status not in {Reservation.Status.PENDING, Reservation.Status.CONFIRMED}:
            messages.error(request, "Only pending or confirmed reservations can be fulfilled.")
            return redirect("dashboard:librarian_circulation")

        copy = None
        if reservation.copy_id:
            copy = BookCopy.objects.select_for_update().filter(pk=reservation.copy_id).first()
        if copy is None or copy.status not in {BookCopy.Status.RESERVED, BookCopy.Status.AVAILABLE}:
            copy = (
                BookCopy.objects.select_for_update()
                .filter(book=reservation.book, status=BookCopy.Status.AVAILABLE)
                .first()
            )
        if copy is None:
            messages.error(request, "No physical copy is available to fulfill this reservation.")
            return redirect("dashboard:librarian_circulation")

        copy.status = BookCopy.Status.BORROWED
        copy.save(update_fields=["status"])

        due_date = timezone.now() + timedelta(days=loan_days)
        borrowing = Borrowing.objects.create(
            user=reservation.user,
            copy=copy,
            issued_by=request.user,
            due_date=due_date,
            status=Borrowing.Status.ACTIVE,
        )
        reservation.copy = copy
        reservation.status = Reservation.Status.FULFILLED
        reservation.save(update_fields=["copy", "status"])

        create_notification(
            user=reservation.user,
            notif_type="RESERVATION",
            title="Reservation Fulfilled & Issued",
            message=(
                f"Your reservation for '{reservation.book.title}' (copy {copy.inventory_number}) "
                f"is now an active loan due {due_date.strftime('%b %d, %Y')}."
            ),
            link=reverse("circulation:my_loans"),
        )
        log_activity(
            request,
            "RESERVATION_FULFILLED",
            "Reservation",
            str(reservation.pk),
            f"Converted reservation #{reservation.pk} to borrowing #{borrowing.pk} ({copy.inventory_number}).",
        )

    messages.success(
        request,
        f"Reservation fulfilled: issued {copy.inventory_number} to {reservation.user.username}.",
    )
    return redirect("dashboard:librarian_circulation")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_cancel_reservation_view(request, pk: int):
    with transaction.atomic():
        reservation = get_object_or_404(
            Reservation.objects.select_for_update().select_related("user", "book", "copy"),
            pk=pk,
        )
        if reservation.status not in {Reservation.Status.PENDING, Reservation.Status.CONFIRMED}:
            messages.error(request, "This reservation is no longer open.")
            return redirect("dashboard:librarian_circulation")

        reservation.status = Reservation.Status.CANCELLED
        reservation.save(update_fields=["status"])

        if reservation.copy_id:
            copy = BookCopy.objects.select_for_update().filter(pk=reservation.copy_id).first()
            if copy and copy.status == BookCopy.Status.RESERVED:
                copy.status = BookCopy.Status.AVAILABLE
                copy.save(update_fields=["status"])

        create_notification(
            user=reservation.user,
            notif_type="RESERVATION",
            title="Reservation Cancelled by Library",
            message=f"Your reservation for '{reservation.book.title}' was cancelled by the circulation desk.",
            link=reverse("circulation:my_loans"),
        )
        log_activity(
            request,
            "RESERVATION_CANCELLED",
            "Reservation",
            str(reservation.pk),
            f"Staff cancelled reservation #{reservation.pk} for {reservation.user.username}.",
        )

    messages.info(request, f"Reservation #{reservation.pk} cancelled.")
    return redirect("dashboard:librarian_circulation")


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
def librarian_reviews_view(request):
    reviews = Review.objects.select_related("book", "user").order_by("-created_at")[:50]
    return render(request, "dashboard/librarian_reviews.html", {"reviews": reviews})


@role_required(User.Role.LIBRARIAN, User.Role.ADMIN)
@require_POST
def librarian_review_delete_view(request, pk: int):
    review = get_object_or_404(Review.objects.select_related("book", "user"), pk=pk)
    details = f"Deleted review by {review.user.username} on '{review.book.title}'."
    review.delete()
    log_activity(request, "REVIEW_MODERATED", "Review", str(pk), details)
    messages.info(request, "Review removed.")
    return redirect("dashboard:librarian_reviews")
