from django.urls import path

from apps.annotations import views

app_name = "annotations"

urlpatterns = [
    path("notes/", views.notes_list_view, name="notes_list"),
    path("api/bookmarks/toggle/", views.toggle_bookmark_api, name="bookmark_toggle"),
    path("api/notes/create/", views.create_note_api, name="note_create"),
    path("api/notes/<int:pk>/update/", views.update_note_api, name="note_update"),
    path("api/notes/<int:pk>/delete/", views.delete_note_api, name="note_delete"),
    path("api/highlights/create/", views.create_highlight_api, name="highlight_create"),
    path("api/highlights/<int:pk>/delete/", views.delete_highlight_api, name="highlight_delete"),
]
