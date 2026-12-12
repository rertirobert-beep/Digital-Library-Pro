from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import role_required
from apps.catalog.models import Book
from apps.circulation.models import Borrowing
from apps.core.models import ActivityLog, LibrarySetting
from apps.core.services import log_activity
from apps.dashboard.forms import StaffCreateUserForm

User = get_user_model()

NUMERIC_SETTING_KEYS = {
    "loan_period_days",
    "max_active_borrowings",
    "reservation_expiry_hours",
}


@role_required(User.Role.ADMIN)
def admin_overview_view(request):
    context = {
        "total_users": User.objects.count(),
        "students_count": User.objects.filter(role=User.Role.STUDENT).count(),
        "librarians_count": User.objects.filter(role=User.Role.LIBRARIAN).count(),
        "admins_count": User.objects.filter(role=User.Role.ADMIN).count(),
        "total_books": Book.objects.count(),
        "active_borrowings": Borrowing.objects.filter(
            status__in=[Borrowing.Status.ACTIVE, Borrowing.Status.OVERDUE]
        ).count(),
        "total_logs": ActivityLog.objects.count(),
        "recent_logs": ActivityLog.objects.select_related("user")[:10],
    }
    return render(request, "dashboard/admin_workspace.html", context)


@role_required(User.Role.ADMIN)
def admin_users_view(request):
    q = request.GET.get("q", "").strip()
    role_filter = request.GET.get("role", "").strip()

    users_qs = User.objects.all().order_by("-created_at", "username")
    if q:
        users_qs = users_qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(department__icontains=q)
        )
    if role_filter in dict(User.Role.choices):
        users_qs = users_qs.filter(role=role_filter)

    return render(
        request,
        "dashboard/admin_users.html",
        {
            "users_list": users_qs,
            "q": q,
            "role_filter": role_filter,
            "role_choices": User.Role.choices,
            "create_form": StaffCreateUserForm(),
        },
    )


@role_required(User.Role.ADMIN)
@require_POST
def admin_user_create_view(request):
    form = StaffCreateUserForm(request.POST)
    if form.is_valid():
        user = form.save()
        log_activity(
            request,
            "USER_CREATED_BY_ADMIN",
            "User",
            str(user.pk),
            f"Admin created {user.role} account '{user.username}'.",
        )
        messages.success(request, f"Account '{user.username}' ({user.get_role_display()}) created.")
    else:
        err_summary = "; ".join(
            f"{field}: {', '.join(errs)}" for field, errs in form.errors.items()
        )
        messages.error(request, f"Could not create account: {err_summary}")
    return redirect("dashboard:admin_users")


@role_required(User.Role.ADMIN)
@require_POST
def admin_user_role_view(request, pk: int):
    target = get_object_or_404(User, pk=pk)
    new_role = (request.POST.get("role") or "").strip().upper()

    if target.pk == request.user.pk:
        messages.error(request, "You cannot change or demote your own administrator role.")
        return redirect("dashboard:admin_users")

    if new_role not in dict(User.Role.choices):
        messages.error(request, "Invalid role selected.")
        return redirect("dashboard:admin_users")

    old_role = target.role
    target.role = new_role
    target.is_staff = new_role in (User.Role.LIBRARIAN, User.Role.ADMIN)
    target.is_superuser = new_role == User.Role.ADMIN
    target.save(update_fields=["role", "is_staff", "is_superuser"])

    log_activity(
        request,
        "USER_ROLE_CHANGED",
        "User",
        str(target.pk),
        f"Changed role of '{target.username}' from {old_role} to {new_role}.",
    )
    messages.success(request, f"Updated '{target.username}' to {target.get_role_display()}.")
    return redirect("dashboard:admin_users")


@role_required(User.Role.ADMIN)
@require_POST
def admin_user_toggle_active_view(request, pk: int):
    target = get_object_or_404(User, pk=pk)

    if target.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own currently logged-in account.")
        return redirect("dashboard:admin_users")

    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])
    state = "activated" if target.is_active else "deactivated"

    log_activity(
        request,
        "USER_ACTIVE_TOGGLED",
        "User",
        str(target.pk),
        f"Account '{target.username}' {state}.",
    )
    messages.info(request, f"Account '{target.username}' has been {state}.")
    return redirect("dashboard:admin_users")


@role_required(User.Role.ADMIN)
def admin_logs_view(request):
    q = request.GET.get("q", "").strip()
    action_filter = request.GET.get("action", "").strip()
    user_filter = request.GET.get("user", "").strip()

    logs_qs = ActivityLog.objects.select_related("user").order_by("-created_at")
    if action_filter:
        logs_qs = logs_qs.filter(action=action_filter)
    if user_filter:
        logs_qs = logs_qs.filter(user__username=user_filter)
    if q:
        logs_qs = logs_qs.filter(
            Q(action__icontains=q)
            | Q(target_model__icontains=q)
            | Q(details__icontains=q)
            | Q(user__username__icontains=q)
        )

    paginator = Paginator(logs_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))
    distinct_actions = list(
        ActivityLog.objects.values_list("action", flat=True).distinct().order_by("action")
    )
    distinct_users = list(User.objects.values_list("username", flat=True).order_by("username"))

    return render(
        request,
        "dashboard/admin_logs.html",
        {
            "page_obj": page_obj,
            "logs": page_obj.object_list,
            "q": q,
            "action_filter": action_filter,
            "user_filter": user_filter,
            "distinct_actions": distinct_actions,
            "distinct_users": distinct_users,
        },
    )


@role_required(User.Role.ADMIN)
def admin_settings_view(request):
    if request.method == "POST":
        key = (request.POST.get("key") or "").strip()
        value = (request.POST.get("value") or "").strip()
        description = (request.POST.get("description") or "").strip()

        if not key or not value:
            messages.error(request, "Both setting key and value are required.")
            return redirect("dashboard:admin_settings")

        if key in NUMERIC_SETTING_KEYS and (not value.isdigit() or int(value) < 1):
            messages.error(request, f"Setting '{key}' must be a positive integer.")
            return redirect("dashboard:admin_settings")

        setting, created = LibrarySetting.objects.get_or_create(
            key=key,
            defaults={"value": value, "description": description},
        )
        if not created:
            setting.value = value
            if description:
                setting.description = description
            setting.save(update_fields=["value", "description", "updated_at"])

        log_activity(
            request,
            "SETTING_UPDATED",
            "LibrarySetting",
            setting.key,
            f"Set '{setting.key}' = '{setting.value}'.",
        )
        messages.success(request, f"Setting '{setting.key}' saved.")
        return redirect("dashboard:admin_settings")

    settings_list = LibrarySetting.objects.all().order_by("key")
    return render(request, "dashboard/admin_settings.html", {"settings_list": settings_list})
