from django.db import transaction

from apps.rbac.models import Permission, Role
from apps.rbac.permission_registry import DEFAULT_ROLES, PERMISSIONS


def sync_permission_registry():
    """Idempotently ensure every codename in PERMISSIONS exists as a row.
    Safe to call on every deploy (called from a post_migrate signal)."""
    for codename, description in PERMISSIONS.items():
        Permission.objects.update_or_create(codename=codename, defaults={"description": description})


@transaction.atomic
def seed_default_roles(tenant):
    """Create the standard Owner/Admin/Member/Read Only roles for a new tenant."""
    sync_permission_registry()
    roles = {}
    for slug, spec in DEFAULT_ROLES.items():
        role, _ = Role.objects.get_or_create(
            tenant=tenant, slug=slug, defaults={"name": spec["name"], "is_system": True}
        )
        perms = Permission.objects.filter(codename__in=spec["permissions"])
        role.permissions.set(perms)
        roles[slug] = role
    return roles
