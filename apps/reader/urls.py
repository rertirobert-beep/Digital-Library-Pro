from django.urls import path

from apps.reader import views

app_name = "reader"

urlpatterns = [
    path("book/<slug:slug>/", views.read_book_view, name="read"),
    path("book/<slug:slug>/pdf/", views.stream_pdf_view, name="stream_pdf"),
    path("api/progress/<slug:slug>/", views.save_progress_api, name="save_progress"),
]
