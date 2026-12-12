from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalog.models import Book
from apps.circulation.models import BookCopy, Borrowing, Reservation
from apps.core.models import ActivityLog
from apps.notifications.services import create_notification


@login_required
def my_loans_view(request):
    now = timezone.now()
    borrowings_qs = (
        Borrowing.objects.filter(user=request.user)
        .select_related("copy", "copy__book", "issued_by")
        .order_by("-borrowed_at")
    )
    active_borrowings = list(
        borrowings_qs.filter(status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE])
    )
    borrowing_history = list(borrowings_qs.filter(status=Borrowing.Status.RETURNED))
    reservations = list(
        Reservation.objects.filter(user=request.user)
        .select_related("book", "copy")
        .order_by("-reserved_at")
    )

    context = {
        "now": now,
        "active_borrowings": active_borrowings,
        "borrowing_history": borrowing_history,
        "reservations": reservations,
    }
    return render(request, "circulation/my_loans.html", context)


@login_required
@require_POST
def reserve_book_view(request, slug: str):
    book = get_object_or_404(Book, slug=slug)

    with transaction.atomic():
        has_active_reservation = Reservation.objects.filter(
            user=request.user,
            book=book,
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
        ).exists()
        if has_active_reservation:
            messages.error(request, f"You already have an active reservation for '{book.title}'.")
            return redirect("catalog:detail", slug=book.slug)

        has_active_borrowing = Borrowing.objects.filter(
            user=request.user,
            copy__book=book,
            status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE],
        ).exists()
        if has_active_borrowing:
            messages.error(request, f"You already have an active borrowing for '{book.title}'.")
            return redirect("catalog:detail", slug=book.slug)

        copy = (
            BookCopy.objects.select_for_update()
            .filter(book=book, status=BookCopy.Status.AVAILABLE)
            .order_by("inventory_number")
            .first()
        )
        if copy is None:
            messages.error(
                request,
                f"No physical copies of '{book.title}' are currently available for reservation.",
            )
            return redirect("catalog:detail", slug=book.slug)

        copy.status = BookCopy.Status.RESERVED
        copy.save(update_fields=["status"])

        expires_at = timezone.now() + timedelta(days=3)
        reservation = Reservation.objects.create(
            user=request.user,
            book=book,
            copy=copy,
            status=Reservation.Status.PENDING,
            expires_at=expires_at,
        )

        create_notification(
            user=request.user,
            notif_type="RESERVATION",
            title="Book Reservation Placed",
            message=(
                f"Copy {copy.inventory_number} of '{book.title}' has been reserved for you "
                f"until {expires_at.strftime('%b %d, %Y')}."
            ),
            link=reverse("circulation:my_loans"),
        )
        ActivityLog.objects.create(
            user=request.user,
            action="RESERVATION_CREATED",
            target_model="Reservation",
            target_id=str(reservation.pk),
            details=f"Reserved copy {copy.inventory_number} of '{book.title}'.",
            ip_address=request.META.get("REMOTE_ADDR"),
        )

    messages.success(
        request,
        f"Reserved copy {copy.inventory_number} of '{book.title}'. Pick it up within 3 days.",
    )
    return redirect("catalog:detail", slug=book.slug)


@login_required
@require_POST
def cancel_reservation_view(request, pk: int):
    with transaction.atomic():
        reservation = get_object_or_404(
            Reservation.objects.select_related("book", "copy"),
            pk=pk,
            user=request.user,
        )
        if reservation.status != Reservation.Status.PENDING:
            messages.error(request, "Only pending reservations can be cancelled.")
            return redirect("circulation:my_loans")

        reservation.status = Reservation.Status.CANCELLED
        reservation.save(update_fields=["status"])

        if reservation.copy_id:
            locked_copy = (
                BookCopy.objects.select_for_update()
                .filter(pk=reservation.copy_id)
                .first()
            )
            if locked_copy and locked_copy.status == BookCopy.Status.RESERVED:
                locked_copy.status = BookCopy.Status.AVAILABLE
                locked_copy.save(update_fields=["status"])

        ActivityLog.objects.create(
            user=request.user,
            action="RESERVATION_CANCELLED",
            target_model="Reservation",
            target_id=str(reservation.pk),
            details=f"Cancelled reservation for '{reservation.book.title}'.",
            ip_address=request.META.get("REMOTE_ADDR"),
        )

    messages.info(request, f"Reservation for '{reservation.book.title}' has been cancelled.")
    return redirect("circulation:my_loans")
