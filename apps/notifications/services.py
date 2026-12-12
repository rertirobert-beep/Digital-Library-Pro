from apps.notifications.models import Notification


def create_notification(
    user,
    notif_type: str,
    title: str,
    message: str,
    link: str = "",
) -> Notification:
    """Create a persistent DB notification for a user."""
    return Notification.objects.create(
        user=user,
        notif_type=notif_type,
        title=title[:200],
        message=message,
        link=link[:300],
    )
