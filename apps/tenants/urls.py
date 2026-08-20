from django.urls import path

from apps.tenants import views

app_name = "tenants"

urlpatterns = [
    path("current/", views.CurrentTenantView.as_view(), name="current"),
]
