from django.urls import path

from apps.analytics import views

app_name = "analytics"

urlpatterns = [
    path("my-reading/", views.student_analytics_view, name="student"),
    path("system/", views.system_analytics_view, name="system"),
]
