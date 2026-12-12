from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.notifications.models import Notification


@login_required
def notification_list_view(request):
    filter_mode = request.GET.get("filter", "").strip().lower()
    qs = Notification.objects.filter(user=request.user).order_by("-created_at")
    if filter_mode == "unread":
        qs = qs.filter(is_read=False)

    context = {
        "notifications": qs,
        "filter_mode": filter_mode,
        "total_count": Notification.objects.filter(user=request.user).count(),
    }
    return render(request, "notifications/notification_list.html", context)


@login_required
@require_POST
def mark_read_view(request, pk: int):
    notif = get_object_or_404(Notification, pk=pk, user=request.user)
    if not notif.is_read:
        notif.is_read = True
        notif.save(update_fields=["is_read"])
    return redirect("notifications:list")


@login_required
@require_POST
def mark_all_read_view(request):
    updated = Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f"Marked {updated} notification(s) as read.")
    return redirect("notifications:list")
