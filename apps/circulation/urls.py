from django.urls import path

from apps.circulation import views

app_name = "circulation"

urlpatterns = [
    path("my-loans/", views.my_loans_view, name="my_loans"),
    path("reserve/<slug:slug>/", views.reserve_book_view, name="reserve_book"),
    path("reservations/<int:pk>/cancel/", views.cancel_reservation_view, name="cancel_reservation"),
]
