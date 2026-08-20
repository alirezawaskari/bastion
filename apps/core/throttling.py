from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from apps.core.tenant_context import get_current_tenant


class TenantScopedUserThrottle(UserRateThrottle):
    """Rate-limits authenticated users per-tenant-per-user, so one noisy
    tenant cannot exhaust the shared throttle budget of another."""

    scope = "user"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        tenant = get_current_tenant()
        tenant_id = tenant.id if tenant else "none"
        ident = f"{tenant_id}:{request.user.pk}"
        return self.cache_format % {"scope": self.scope, "ident": ident}


class TenantScopedAnonThrottle(AnonRateThrottle):
    scope = "anon"

    def get_cache_key(self, request, view):
        tenant = get_current_tenant()
        tenant_id = tenant.id if tenant else "none"
        ident = f"{tenant_id}:{self.get_ident(request)}"
        return self.cache_format % {"scope": self.scope, "ident": ident}


class APIKeyRateThrottle(UserRateThrottle):
    """Applied to views authenticated via API key instead of JWT."""

    scope = "api_key"

    def get_cache_key(self, request, view):
        api_key = getattr(request, "auth", None)
        if api_key is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": str(getattr(api_key, "id", api_key))}


class AuthEndpointThrottle(AnonRateThrottle):
    """Stricter limit for login/token endpoints to blunt credential stuffing."""

    scope = "auth"
