from django.conf import settings
from django.utils.deprecation import MiddlewareMixin

from apps.core.tenant_context import reset_current_tenant, set_current_tenant
from apps.tenants.models import Tenant


class TenantResolutionMiddleware(MiddlewareMixin):
    """
    Resolves the tenant for the current request (by API key, subdomain, or
    the X-Tenant-ID header) and binds it to a context-local so every
    tenant-scoped queryset is filtered automatically for the lifetime of the
    request.

    This middleware deliberately does NOT enforce that the caller belongs to
    the resolved tenant — Django middleware runs *before* DRF resolves
    request.user (JWT/API-key authentication happens later, inside
    APIView.dispatch), so request.user here is still an unauthenticated
    AnonymousUser for token-based clients and a membership check at this
    layer would silently never fire. That enforcement lives in
    apps.core.permissions.IsTenantMember, which runs as a DRF permission
    after authentication has completed.
    """

    def process_request(self, request):
        tenant = self._resolve_tenant(request)
        request.tenant = tenant
        request._tenant_context_token = set_current_tenant(tenant)

    def process_response(self, request, response):
        token = getattr(request, "_tenant_context_token", None)
        if token is not None:
            reset_current_tenant(token)
        return response

    def _resolve_tenant(self, request):
        api_key_value = request.headers.get("X-API-Key")
        if api_key_value:
            from apps.apikeys.hashing import hash_api_key
            from apps.apikeys.models import APIKey

            api_key = (
                APIKey.unscoped_objects.filter(key_hash=hash_api_key(api_key_value))
                .select_related("tenant")
                .first()
            )
            if api_key is not None and api_key.is_valid:
                return api_key.tenant

        header_value = request.headers.get(settings.TENANT_HEADER)
        if header_value:
            if _looks_like_uuid(header_value):
                return Tenant.objects.filter(pk=header_value).first()
            return Tenant.objects.filter(slug=header_value).first()

        host = request.get_host().split(":")[0]
        base_domain = settings.TENANT_BASE_DOMAIN
        if host.endswith(f".{base_domain}"):
            subdomain = host[: -(len(base_domain) + 1)]
            if subdomain and subdomain != "www":
                return Tenant.objects.filter(slug=subdomain).first()
        return None


def _looks_like_uuid(value: str) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, AttributeError):
        return False
