from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from apps.core.models import TimeStampedModel, UUIDModel
from apps.users.managers import UserManager


class User(AbstractBaseUser, PermissionsMixin, UUIDModel, TimeStampedModel):
    """
    Global identity, not tenant-scoped: the same person can belong to
    multiple tenants (e.g. a consultant working with several customers),
    each membership carrying its own role. `is_superuser` is reserved for
    platform operators and bypasses tenant membership checks — keep that
    set tiny and audited.
    """

    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        db_table = "users_user"

    def __str__(self):
        return self.email

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email


class TenantMembership(UUIDModel, TimeStampedModel):
    """The join between a User and a Tenant, carrying the RBAC Role that
    applies to that user within that tenant."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="memberships")
    role = models.ForeignKey("rbac.Role", on_delete=models.PROTECT, related_name="memberships", null=True)
    is_active = models.BooleanField(default=True)
    invited_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="sent_invites"
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "users_tenant_membership"
        unique_together = ("user", "tenant")
        indexes = [models.Index(fields=["tenant", "user"])]

    def __str__(self):
        return f"{self.user.email} @ {self.tenant.slug} ({self.role.slug if self.role else 'no-role'})"
