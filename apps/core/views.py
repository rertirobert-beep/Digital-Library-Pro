from django.http import HttpRequest, JsonResponse
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from apps.core.translations import SUPPORTED_LANGUAGES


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
