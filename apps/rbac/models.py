from django.db import models

from apps.core.models import TimeStampedModel, UUIDModel


class Permission(UUIDModel, TimeStampedModel):
    """
    Global registry of fine-grained permission codenames, e.g.
    "billing.manage_subscription", "members.invite", "audit.view".
    Not tenant-scoped: the catalogue of *possible* permissions is the same
    for every tenant; which ones a given Role grants is tenant-specific.
    """

    codename = models.SlugField(max_length=100, unique=True)
    description = models.CharField(max_length=255)

    class Meta:
        db_table = "rbac_permission"
        ordering = ["codename"]

    def __str__(self):
        return self.codename


class Role(UUIDModel, TimeStampedModel):
    """
    A named bundle of permissions scoped to a single tenant. Every tenant
    gets a default set of system roles (Owner, Admin, Member, Read Only)
    created via `apps.rbac.services.seed_default_roles`; tenants may also
    define custom roles.
    """

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="roles")
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100)
    is_system = models.BooleanField(default=False)
    permissions = models.ManyToManyField(Permission, related_name="roles", blank=True)

    class Meta:
        db_table = "rbac_role"
        unique_together = ("tenant", "slug")
        ordering = ["name"]

    def __str__(self):
        return f"{self.tenant.slug}:{self.slug}"

    def has_permission(self, codename: str) -> bool:
        return self.permissions.filter(codename=codename).exists()
