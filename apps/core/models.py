from django.conf import settings
from django.db import models
from django.utils import timezone


class ActivityLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="activity_logs",
    )
    action = models.CharField(max_length=100, db_index=True)
    target_model = models.CharField(max_length=100, blank=True, db_index=True)
    target_id = models.CharField(max_length=64, blank=True)
    details = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        actor = self.user if self.user else "System"
        return f"{actor}: {self.action} ({self.target_model}#{self.target_id})"


class LibrarySetting(models.Model):
    key = models.CharField(max_length=100, unique=True, db_index=True)
    value = models.TextField()
    description = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]

    def __str__(self) -> str:
        return f"{self.key}={self.value[:40]}"


class UserSubscription(models.Model):
    class Plan(models.TextChoices):
        FREE = "free", "Basic (Free)"
        PRO = "pro", "LIBRORA PRO"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscription",
    )
    plan = models.CharField(
        max_length=20,
        choices=Plan.choices,
        default=Plan.FREE,
        db_index=True,
    )
    expires_at = models.DateTimeField(blank=True, null=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    @property
    def is_pro_active(self) -> bool:
        if not self.is_active or self.plan != self.Plan.PRO:
            return False
        if self.expires_at and self.expires_at < timezone.now():
            return False
        return True

    def __str__(self) -> str:
        return f"{self.user} — {self.get_plan_display()}"


class PaymentTransaction(models.Model):
    class Method(models.TextChoices):
        KASPI_QR = "kaspi_qr", "Kaspi QR"
        CARD = "card", "Bank Card"

    class Status(models.TextChoices):
        PAID = "paid", "Paid"
        PENDING = "pending", "Pending"
        REFUNDED = "refunded", "Refunded"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payment_transactions",
    )
    book = models.ForeignKey(
        "catalog.Book",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="payment_transactions",
    )
    plan_name = models.CharField(max_length=160)
    amount_kzt = models.PositiveIntegerField(default=0)
    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.KASPI_QR,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PAID,
        db_index=True,
    )
    receipt_code = models.CharField(max_length=40, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.receipt_code} — {self.user} ({self.amount_kzt} KZT)"
