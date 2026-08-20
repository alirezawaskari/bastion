from rest_framework.permissions import BasePermission

from apps.core.tenant_context import get_current_tenant


class IsTenantMember(BasePermission):
    """
    Blocks any request that isn't scoped to a resolved, active tenant AND
    whose authenticated user isn't an active member of that tenant.

    This check intentionally happens here — a DRF permission, evaluated
    after authentication has run in APIView.dispatch — rather than in
    TenantResolutionMiddleware. Django middleware runs before DRF resolves
    request.user (JWT/API-key auth happens inside the view layer), so a
    membership check placed in middleware would silently never fire for
    token-authenticated requests. Placing it here is what actually stops a
    user with a valid JWT from reading another tenant's data by sending an
    X-Tenant-ID header for a tenant they don't belong to.
    """

    message = "You are not a member of this tenant."

    def has_permission(self, request, view):
        tenant = get_current_tenant()
        if tenant is None or not tenant.is_active:
            return False
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser:
            return True
        return request.user.memberships.filter(tenant=tenant, is_active=True).exists()


class BelongsToRequestTenant(BasePermission):
    """
    Object-level guard: the object must belong to the tenant bound to the
    current request context. This is the last line of defense against IDOR —
    even if a queryset bug lets an object outside the tenant's manager
    filter slip through, this permission still rejects it.

    Views using TenantScopedModel querysets already get this for free via
    the manager, but this class is applied explicitly on any view that
    accepts an object by primary key to guard against future regressions.
    """

    def has_object_permission(self, request, view, obj):
        tenant = get_current_tenant()
        obj_tenant_id = getattr(obj, "tenant_id", None)
        return tenant is not None and obj_tenant_id == tenant.id


class HasTenantPermission(BasePermission):
    """Factory for a permission class requiring one or more RBAC permission
    codenames (see apps.rbac.permission_registry) on the caller's role
    within the current tenant."""

    required_permissions: tuple = ()

    def has_permission(self, request, view):
        tenant = get_current_tenant()
        if tenant is None or not request.user.is_authenticated:
            return False
        membership = (
            request.user.memberships.filter(tenant=tenant, is_active=True).select_related("role").first()
        )
        if membership is None or membership.role is None:
            return False
        request.tenant_membership = membership
        if not self.required_permissions:
            return True
        granted = set(membership.role.permissions.values_list("codename", flat=True))
        return all(perm in granted for perm in self.required_permissions)


def require_permissions(*codenames):
    return type("_HasTenantPermission", (HasTenantPermission,), {"required_permissions": codenames})
