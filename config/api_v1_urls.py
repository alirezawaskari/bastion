from django.urls import include, path

urlpatterns = [
    path("auth/", include("apps.users.urls")),
    path("tenants/", include("apps.tenants.urls")),
    path("rbac/", include("apps.rbac.urls")),
    path("orgs/", include("apps.organizations.urls")),
    path("billing/", include("apps.billing.urls")),
    path("keys/", include("apps.apikeys.urls")),
    path("audit-logs/", include("apps.audit.urls")),
]
