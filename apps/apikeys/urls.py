from django.urls import path

from apps.apikeys import views

app_name = "apikeys"

urlpatterns = [
    path("", views.APIKeyListCreateView.as_view(), name="list-create"),
    path("<uuid:key_id>/revoke/", views.APIKeyRevokeView.as_view(), name="revoke"),
]
