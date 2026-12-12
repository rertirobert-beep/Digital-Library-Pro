from django.urls import path

from apps.catalog import views

app_name = "catalog"

urlpatterns = [
    path("", views.book_list_view, name="list"),
    path("<slug:slug>/", views.book_detail_view, name="detail"),
    path("<slug:slug>/review/", views.submit_review_view, name="submit_review"),
]
