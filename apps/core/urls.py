from django.urls import path

from apps.core import views

app_name = "core"

urlpatterns = [
    path("set-language/<str:lang>/", views.set_language_view, name="set_language"),
    path("checkout/", views.checkout_view, name="checkout"),
    path("checkout/confirm/", views.checkout_confirm_view, name="checkout_confirm"),
]
