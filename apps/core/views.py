from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.catalog.models import Book
from apps.core.billing import (
    PRO_MONTHLY_PRICE_KZT,
    activate_pro_subscription,
    generate_receipt_code,
    user_has_book_access,
    user_has_pro,
)
from apps.core.models import PaymentTransaction
from apps.core.services import log_activity
from apps.core.translations import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, get_translations

User = get_user_model()


def health_check(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok", "app": "LIBRORA Enterprise"})


def set_language_view(request: HttpRequest, lang: str):
    code = (lang or "").strip().lower()
    if code in SUPPORTED_LANGUAGES:
        request.session["librora_lang"] = code

    referer = request.META.get("HTTP_REFERER", "")
    if referer and url_has_allowed_host_and_scheme(
        url=referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(referer)
    return redirect("/")


def checkout_view(request: HttpRequest):
    mode = (request.GET.get("mode") or "pro").strip().lower()
    book_slug = (request.GET.get("book") or "").strip()
    book = None
    if book_slug:
        book = get_object_or_404(Book.objects.prefetch_related("authors"), slug=book_slug)

    if mode == "book" and book and book.is_pro:
        checkout_mode = "book"
        amount_kzt = book.price_kzt
        item_title = book.title
    else:
        checkout_mode = "pro"
        amount_kzt = PRO_MONTHLY_PRICE_KZT
        item_title = "LIBRORA PRO"

    context = {
        "checkout_mode": checkout_mode,
        "book": book,
        "amount_kzt": amount_kzt,
        "item_title": item_title,
        "pro_price_kzt": PRO_MONTHLY_PRICE_KZT,
        "already_has_access": bool(book and user_has_book_access(request.user, book)),
        "has_pro_sub": user_has_pro(request.user),
    }
    return render(request, "core/checkout.html", context)


@require_POST
def checkout_confirm_view(request: HttpRequest):
    lang_code = request.session.get("librora_lang", DEFAULT_LANGUAGE)
    _, labels = get_translations(lang_code)

    if not request.user.is_authenticated:
        demo_user = (
            User.objects.filter(username="student", is_active=True).first()
            or User.objects.filter(role="STUDENT", is_active=True).first()
            or User.objects.filter(is_active=True).first()
        )
        if demo_user is None:
            return redirect("accounts:login")
        login(request, demo_user, backend="django.contrib.auth.backends.ModelBackend")

    mode = (request.POST.get("mode") or "pro").strip().lower()
    book_slug = (request.POST.get("book_slug") or "").strip()
    method = (request.POST.get("method") or PaymentTransaction.Method.KASPI_QR).strip().lower()
    if method not in PaymentTransaction.Method.values:
        method = PaymentTransaction.Method.KASPI_QR

    book = None
    if book_slug:
        book = get_object_or_404(Book, slug=book_slug)

    with transaction.atomic():
        receipt_code = generate_receipt_code()
        if mode == "book" and book and book.is_pro:
            tx = PaymentTransaction.objects.create(
                user=request.user,
                book=book,
                plan_name=book.title,
                amount_kzt=book.price_kzt,
                method=method,
                status=PaymentTransaction.Status.PAID,
                receipt_code=receipt_code,
            )
            log_activity(
                request,
                action="BOOK_PURCHASED_SANDBOX",
                target_model="PaymentTransaction",
                target_id=str(tx.pk),
                details=f"Sandbox purchase of '{book.title}' ({tx.amount_kzt} KZT, {tx.method}, {tx.receipt_code}).",
            )
            messages.success(
                request,
                labels["pay_success_book"].format(title=book.title, receipt=tx.receipt_code),
            )
            return redirect("catalog:detail", slug=book.slug)

        sub = activate_pro_subscription(request.user, days=30)
        tx = PaymentTransaction.objects.create(
            user=request.user,
            book=None,
            plan_name="LIBRORA PRO (30d)",
            amount_kzt=PRO_MONTHLY_PRICE_KZT,
            method=method,
            status=PaymentTransaction.Status.PAID,
            receipt_code=receipt_code,
        )
        log_activity(
            request,
            action="PRO_SUBSCRIPTION_ACTIVATED_SANDBOX",
            target_model="UserSubscription",
            target_id=str(sub.pk),
            details=f"Activated LIBRORA PRO ({tx.amount_kzt} KZT, {tx.method}, {tx.receipt_code}).",
        )
        messages.success(
            request,
            labels["pay_success_pro"].format(receipt=tx.receipt_code),
        )

    if book:
        return redirect("catalog:detail", slug=book.slug)
    return redirect(f"{reverse('accounts:profile')}?tab=billing")
