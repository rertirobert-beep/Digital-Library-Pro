import secrets
from datetime import timedelta

from django.utils import timezone

from apps.core.models import PaymentTransaction, UserSubscription

PRO_MONTHLY_PRICE_KZT = 10990


def generate_receipt_code() -> str:
    year = timezone.now().year
    for _ in range(10):
        code = f"LBR-{year}-{secrets.token_hex(2).upper()}"
        if not PaymentTransaction.objects.filter(receipt_code=code).exists():
            return code
    return f"LBR-{year}-{secrets.token_hex(4).upper()}"


def user_has_pro(user, session=None) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if session is not None and session.get("sandbox_pro_active") is True:
        return True
    sub = UserSubscription.objects.filter(user=user).first()
    return bool(sub and sub.is_pro_active)


def user_has_book_access(user, book, session=None) -> bool:
    if not book.is_pro:
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user_has_pro(user, session=session):
        return True
    if session is not None:
        unlocked = session.get("sandbox_unlocked_books") or []
        if book.slug in unlocked:
            return True
    return PaymentTransaction.objects.filter(
        user=user,
        book=book,
        status=PaymentTransaction.Status.PAID,
    ).exists()


def mark_session_unlocked(session, *, book_slug: str | None = None, is_pro: bool = False) -> None:
    if session is None:
        return
    if is_pro:
        session["sandbox_pro_active"] = True
    if book_slug:
        unlocked = list(session.get("sandbox_unlocked_books") or [])
        if book_slug not in unlocked:
            unlocked.append(book_slug)
            session["sandbox_unlocked_books"] = unlocked


def activate_pro_subscription(user, days: int = 30) -> UserSubscription:
    now = timezone.now()
    sub, _ = UserSubscription.objects.get_or_create(user=user)
    base_time = sub.expires_at if (sub.is_pro_active and sub.expires_at and sub.expires_at > now) else now
    sub.plan = UserSubscription.Plan.PRO
    sub.is_active = True
    sub.expires_at = base_time + timedelta(days=days)
    sub.save(update_fields=["plan", "is_active", "expires_at", "updated_at"])
    return sub
