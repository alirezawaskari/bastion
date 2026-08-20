from django.urls import path

from apps.rbac import views

app_name = "rbac"

urlpatterns = [
    path("roles/", views.RoleListView.as_view(), name="role-list"),
]
