from rest_framework import authentication, exceptions

from apps.apikeys.hashing import hash_api_key
from apps.apikeys.models import APIKey

API_KEY_HEADER = "X-API-Key"


class APIKeyAuthentication(authentication.BaseAuthentication):
    """
    Authenticates requests carrying an `X-API-Key` header. The tenant for
    such a request is resolved from the key itself (see
    apps.core.middleware.TenantResolutionMiddleware), so the caller does not
    need to also send X-Tenant-ID — and if they do, it must match the key's
    own tenant or the request is rejected, preventing a key from one tenant
    being used to address another.
    """

    def authenticate(self, request):
        raw_key = request.headers.get(API_KEY_HEADER)
        if not raw_key:
            return None

        key_hash = hash_api_key(raw_key)
        api_key = (
            APIKey.unscoped_objects.filter(key_hash=key_hash).select_related("tenant", "created_by").first()
        )
        if api_key is None or not api_key.is_valid:
            raise exceptions.AuthenticationFailed("Invalid or revoked API key.")

        request_tenant = getattr(request, "tenant", None)
        if request_tenant is not None and request_tenant.id != api_key.tenant_id:
            raise exceptions.AuthenticationFailed("API key does not belong to the requested tenant.")

        if api_key.created_by is None:
            raise exceptions.AuthenticationFailed("API key has no associated user.")

        api_key.mark_used()
        return (api_key.created_by, api_key)
