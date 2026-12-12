from django.urls import path

from apps.dashboard import admin_views, librarian_views, views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),
    # Librarian Workspace (LIBRARIAN & ADMIN)
    path("dashboard/librarian/", librarian_views.librarian_overview_view, name="librarian"),
    path("dashboard/librarian/books/", librarian_views.librarian_books_view, name="librarian_books"),
    path("dashboard/librarian/books/create/", librarian_views.librarian_book_create_view, name="librarian_book_create"),
    path("dashboard/librarian/books/<int:pk>/edit/", librarian_views.librarian_book_edit_view, name="librarian_book_edit"),
    path("dashboard/librarian/books/<int:pk>/delete/", librarian_views.librarian_book_delete_view, name="librarian_book_delete"),
    path("dashboard/librarian/taxonomy/", librarian_views.librarian_taxonomy_view, name="librarian_taxonomy"),
    path("dashboard/librarian/taxonomy/categories/create/", librarian_views.librarian_category_create_view, name="librarian_category_create"),
    path("dashboard/librarian/taxonomy/categories/<int:pk>/delete/", librarian_views.librarian_category_delete_view, name="librarian_category_delete"),
    path("dashboard/librarian/taxonomy/authors/create/", librarian_views.librarian_author_create_view, name="librarian_author_create"),
    path("dashboard/librarian/taxonomy/authors/<int:pk>/delete/", librarian_views.librarian_author_delete_view, name="librarian_author_delete"),
    path("dashboard/librarian/copies/", librarian_views.librarian_copies_view, name="librarian_copies"),
    path("dashboard/librarian/copies/create/", librarian_views.librarian_copy_create_view, name="librarian_copy_create"),
    path("dashboard/librarian/copies/<int:pk>/status/", librarian_views.librarian_copy_status_view, name="librarian_copy_status"),
    path("dashboard/librarian/circulation/", librarian_views.librarian_circulation_view, name="librarian_circulation"),
    path("dashboard/librarian/circulation/issue/", librarian_views.librarian_issue_book_view, name="librarian_issue_book"),
    path("dashboard/librarian/circulation/return/<int:pk>/", librarian_views.librarian_return_book_view, name="librarian_return_book"),
    path("dashboard/librarian/circulation/reservations/<int:pk>/fulfill/", librarian_views.librarian_fulfill_reservation_view, name="librarian_fulfill_reservation"),
    path("dashboard/librarian/circulation/reservations/<int:pk>/cancel/", librarian_views.librarian_cancel_reservation_view, name="librarian_cancel_reservation"),
    path("dashboard/librarian/reviews/", librarian_views.librarian_reviews_view, name="librarian_reviews"),
    path("dashboard/librarian/reviews/<int:pk>/delete/", librarian_views.librarian_review_delete_view, name="librarian_review_delete"),
    # Administrator Workspace (ADMIN only)
    path("dashboard/admin-zone/", admin_views.admin_overview_view, name="admin_zone"),
    path("dashboard/admin-zone/users/", admin_views.admin_users_view, name="admin_users"),
    path("dashboard/admin-zone/users/create/", admin_views.admin_user_create_view, name="admin_user_create"),
    path("dashboard/admin-zone/users/<int:pk>/role/", admin_views.admin_user_role_view, name="admin_user_role"),
    path("dashboard/admin-zone/users/<int:pk>/toggle-active/", admin_views.admin_user_toggle_active_view, name="admin_user_toggle_active"),
    path("dashboard/admin-zone/logs/", admin_views.admin_logs_view, name="admin_logs"),
    path("dashboard/admin-zone/settings/", admin_views.admin_settings_view, name="admin_settings"),
]
