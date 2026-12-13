from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.forms import LoginForm, ProfileUpdateForm, RegisterForm
from apps.annotations.models import Bookmark, Highlight, Note
from apps.bookshelf.models import Collection, ShelfItem
from apps.circulation.models import Borrowing, Reservation
from apps.core.billing import PRO_MONTHLY_PRICE_KZT, user_has_pro
from apps.core.models import ActivityLog, PaymentTransaction, UserSubscription
from apps.core.services import get_client_ip
from apps.core.translations import DEFAULT_LANGUAGE, get_translations
from apps.reader.models import ReadingProgress


def _get_client_ip(request) -> str | None:
    return get_client_ip(request)


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:home")

    lang_code = request.session.get("librora_lang", DEFAULT_LANGUAGE)
    _, labels = get_translations(lang_code)

    next_url = request.GET.get("next") or request.POST.get("next") or ""
    form = LoginForm(request, data=request.POST or None)
    form.fields["username"].widget.attrs["placeholder"] = labels["auth_username_ph"]
    form.fields["password"].widget.attrs["placeholder"] = labels["auth_password_ph"]

    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        demo_enabled = settings.DEBUG or getattr(settings, "ENABLE_DEMO_LOGIN", False)
        demo_name = ""
        if demo_enabled:
            demo_name = (request.POST.get("demo_display_name") or "").strip()[:50]
            if demo_name:
                request.session["demo_display_name"] = demo_name
            else:
                request.session.pop("demo_display_name", None)

        ActivityLog.objects.create(
            user=user,
            action="USER_LOGIN",
            target_model="User",
            target_id=str(user.pk),
            details=f"User {user.username} signed in.",
            ip_address=_get_client_ip(request),
        )
        greeting_name = demo_name or user.first_name or user.username
        messages.success(request, labels["msg_welcome_back"].format(name=greeting_name))
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("dashboard:home")

    return render(
        request,
        "accounts/login.html",
        {
            "form": form,
            "next": next_url,
            "debug_mode": settings.DEBUG or getattr(settings, "ENABLE_DEMO_LOGIN", False),
        },
    )


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:home")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        ActivityLog.objects.create(
            user=user,
            action="USER_REGISTERED",
            target_model="User",
            target_id=str(user.pk),
            details=f"New student account '{user.username}' registered.",
            ip_address=_get_client_ip(request),
        )
        messages.success(request, "Your LIBRORA student account has been created.")
        return redirect("dashboard:home")

    return render(request, "accounts/register.html", {"form": form})


@require_POST
def logout_view(request):
    lang_code = request.session.get("librora_lang", DEFAULT_LANGUAGE)
    _, labels = get_translations(lang_code)
    if request.user.is_authenticated:
        ActivityLog.objects.create(
            user=request.user,
            action="USER_LOGOUT",
            target_model="User",
            target_id=str(request.user.pk),
            details=f"User {request.user.username} signed out.",
            ip_address=_get_client_ip(request),
        )
        request.session.pop("demo_display_name", None)
        logout(request)
        request.session["librora_lang"] = lang_code
        messages.info(request, labels["msg_logged_out"])
    return redirect("accounts:login")


@login_required
def profile_view(request):
    user = request.user
    valid_tabs = {"books", "collections", "notes", "loans", "settings"}
    active_tab = request.GET.get("tab", "books").strip().lower()
    if active_tab not in valid_tabs:
        active_tab = "books"

    form = ProfileUpdateForm(
        request.POST or None,
        request.FILES or None,
        instance=user,
    )
    if request.method == "POST":
        if form.is_valid():
            form.save()
            ActivityLog.objects.create(
                user=user,
                action="PROFILE_UPDATED",
                target_model="User",
                target_id=str(user.pk),
                details="Updated profile settings.",
                ip_address=_get_client_ip(request),
            )
            messages.success(request, "Profile updated successfully.")
            return redirect(f"{reverse('accounts:profile')}?tab=settings")
        active_tab = "settings"

    reading_progress = list(
        ReadingProgress.objects.filter(user=user, is_completed=False)
        .select_related("book")
        .prefetch_related("book__authors")
        .order_by("-last_read_at")[:8]
    )
    completed_count = ReadingProgress.objects.filter(user=user, is_completed=True).count()
    goal_target = max(1, user.reading_goal_books or 12)
    goal_percent = min(100, round((completed_count / goal_target) * 100))

    shelf_qs = ShelfItem.objects.filter(user=user).select_related("book").prefetch_related("book__authors")
    favorites = list(shelf_qs.filter(status=ShelfItem.Status.FAVORITE)[:8])
    want_to_read = list(shelf_qs.filter(status=ShelfItem.Status.WANT_TO_READ)[:6])
    completed_shelf = list(shelf_qs.filter(status=ShelfItem.Status.COMPLETED)[:6])

    collections = list(
        Collection.objects.filter(user=user)
        .annotate(book_count=Count("collection_books"))
        .prefetch_related("collection_books__book")
        .order_by("-created_at")[:8]
    )

    recent_notes = list(Note.objects.filter(user=user).select_related("book").order_by("-updated_at")[:6])
    recent_highlights = list(Highlight.objects.filter(user=user).select_related("book").order_by("-created_at")[:6])
    recent_bookmarks = list(Bookmark.objects.filter(user=user).select_related("book").order_by("-created_at")[:6])

    active_borrowings = list(
        Borrowing.objects.filter(
            user=user,
            status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE],
        )
        .select_related("copy", "copy__book")
        .order_by("due_date")
    )
    active_reservations = list(
        Reservation.objects.filter(
            user=user,
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
        )
        .select_related("book", "copy")
        .order_by("-reserved_at")
    )

    context = {
        "form": form,
        "active_tab": active_tab,
        "now": timezone.now(),
        "goal_target": goal_target,
        "goal_percent": goal_percent,
        "completed_count": completed_count,
        "stat_reading": ReadingProgress.objects.filter(user=user, is_completed=False).count(),
        "stat_favorites": shelf_qs.filter(status=ShelfItem.Status.FAVORITE).count(),
        "stat_notes": Note.objects.filter(user=user).count() + Highlight.objects.filter(user=user).count(),
        "stat_loans": len(active_borrowings) + len(active_reservations),
        "reading_progress": reading_progress,
        "favorites": favorites,
        "want_to_read": want_to_read,
        "completed_shelf": completed_shelf,
        "collections": collections,
        "recent_notes": recent_notes,
        "recent_highlights": recent_highlights,
        "recent_bookmarks": recent_bookmarks,
        "active_borrowings": active_borrowings,
        "active_reservations": active_reservations,
        "subscription": UserSubscription.objects.filter(user=user).first(),
        "has_pro_sub": user_has_pro(user, session=request.session),
        "transactions": list(
            PaymentTransaction.objects.filter(user=user)
            .select_related("book")
            .order_by("-created_at")[:25]
        ),
        "pro_price_kzt": PRO_MONTHLY_PRICE_KZT,
    }
    return render(request, "accounts/profile.html", context)
