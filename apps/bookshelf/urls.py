from django.urls import path

from apps.bookshelf import views

app_name = "bookshelf"

urlpatterns = [
    path("", views.bookshelf_index_view, name="index"),
    path("toggle-favorite/<slug:slug>/", views.toggle_favorite_view, name="toggle_favorite"),
    path("set-status/<slug:slug>/", views.set_status_view, name="set_status"),
    path("collections/create/", views.collection_create_view, name="collection_create"),
    path("collections/add-book/", views.collection_add_book_view, name="collection_add_book"),
    path("collections/<int:pk>/", views.collection_detail_view, name="collection_detail"),
    path("collections/<int:pk>/delete/", views.collection_delete_view, name="collection_delete"),
    path(
        "collections/<int:pk>/remove-book/<int:book_id>/",
        views.collection_remove_book_view,
        name="collection_remove_book",
    ),
]
