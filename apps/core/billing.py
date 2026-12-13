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


def user_has_pro(user) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    sub = UserSubscription.objects.filter(user=user).first()
    return bool(sub and sub.is_pro_active)


def user_has_book_access(user, book) -> bool:
    if not book.is_pro:
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user_has_pro(user):
        return True
    return PaymentTransaction.objects.filter(
        user=user,
        book=book,
        status=PaymentTransaction.Status.PAID,
    ).exists()


def activate_pro_subscription(user, days: int = 30) -> UserSubscription:
    now = timezone.now()
    sub, _ = UserSubscription.objects.get_or_create(user=user)
    base_time = sub.expires_at if (sub.is_pro_active and sub.expires_at and sub.expires_at > now) else now
    sub.plan = UserSubscription.Plan.PRO
    sub.is_active = True
    sub.expires_at = base_time + timedelta(days=days)
    sub.save(update_fields=["plan", "is_active", "expires_at", "updated_at"])
    return sub
