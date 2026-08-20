"""
Thread/async-local tenant context.

The middleware resolves the current tenant once per request and binds it
here. All tenant-scoped querysets read from this context, so a bug in a
single view cannot leak another tenant's rows as long as the context was
set correctly for the request. Tests exercise this guarantee directly by
switching context between two tenants inside the same process.
"""

import contextvars

_current_tenant: contextvars.ContextVar = contextvars.ContextVar("current_tenant", default=None)


def get_current_tenant():
    return _current_tenant.get()


def set_current_tenant(tenant):
    return _current_tenant.set(tenant)


def reset_current_tenant(token):
    _current_tenant.reset(token)


class tenant_context:
    """Context manager to scope a block of code to a specific tenant.

    Usage:
        with tenant_context(tenant):
            Invoice.objects.all()  # scoped to `tenant`
    """

    def __init__(self, tenant):
        self.tenant = tenant
        self._token = None

    def __enter__(self):
        self._token = set_current_tenant(self.tenant)
        return self.tenant

    def __exit__(self, exc_type, exc_val, exc_tb):
        reset_current_tenant(self._token)
