from django.conf import settings

from apps.core.translations import DEFAULT_LANGUAGE, get_translations
from apps.notifications.models import Notification


def librora_context(request):
    user = getattr(request, "user", None)
    session = getattr(request, "session", None)
    if user and user.is_authenticated:
        unread_count = Notification.objects.filter(user=user, is_read=False).count()
        current_role = getattr(user, "role", "STUDENT")
        demo_enabled = settings.DEBUG or getattr(settings, "ENABLE_DEMO_LOGIN", False)
        demo_name = (
            (session.get("demo_display_name") or "").strip()
            if (demo_enabled and session is not None)
            else ""
        )
        display_name = demo_name or user.first_name or user.username
        display_full_name = demo_name or user.get_full_name() or user.username
    else:
        unread_count = 0
        current_role = None
        display_name = ""
        display_full_name = ""

    session_lang = session.get("librora_lang", DEFAULT_LANGUAGE) if session is not None else DEFAULT_LANGUAGE
    current_lang, labels = get_translations(session_lang)

    return {
        "unread_notifications_count": unread_count,
        "current_role": current_role,
        "current_lang": current_lang,
        "display_name": display_name,
        "display_full_name": display_full_name,
        "L": labels,
    }
