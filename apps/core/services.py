import ipaddress

from apps.core.models import ActivityLog


def get_client_ip(request) -> str | None:
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    raw_ip = forwarded.split(",")[0].strip() if forwarded else (request.META.get("REMOTE_ADDR") or "").strip()
    if not raw_ip:
        return None
    try:
        return str(ipaddress.ip_address(raw_ip))
    except ValueError:
        return None


def log_activity(
    request,
    action: str,
    target_model: str,
    target_id: str = "",
    details: str = "",
) -> ActivityLog:
    """Persist an audit trail entry for user or system actions."""
    user = getattr(request, "user", None)
    if user is not None and not user.is_authenticated:
        user = None
    return ActivityLog.objects.create(
        user=user,
        action=action[:100],
        target_model=target_model[:100],
        target_id=str(target_id)[:64],
        details=details[:2000],
        ip_address=get_client_ip(request),
    )
