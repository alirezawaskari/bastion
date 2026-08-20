"""Redis cache helpers with mandatory tenant-namespacing.

Every cache key is prefixed with the tenant id so that a cache stampede or a
copy-pasted key literal can never mix data between tenants — the same class
of bug this starter kit guards against at the database layer.
"""

from django.core.cache import cache

from apps.core.tenant_context import get_current_tenant

DEFAULT_TIMEOUT = 300


def _namespaced_key(key: str) -> str:
    tenant = get_current_tenant()
    tenant_part = str(tenant.id) if tenant else "global"
    return f"t:{tenant_part}:{key}"


def cache_get(key: str, default=None):
    return cache.get(_namespaced_key(key), default)


def cache_set(key: str, value, timeout: int = DEFAULT_TIMEOUT):
    cache.set(_namespaced_key(key), value, timeout)


def cache_delete(key: str):
    cache.delete(_namespaced_key(key))


def cache_get_or_set(key: str, callable_, timeout: int = DEFAULT_TIMEOUT):
    return cache.get_or_set(_namespaced_key(key), callable_, timeout)
