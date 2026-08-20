import uuid

from django.db import models
from django.utils.text import slugify

from apps.core.models import SoftDeleteModel, TimeStampedModel, UUIDModel


class Tenant(UUIDModel, TimeStampedModel, SoftDeleteModel):
    """
    The isolation boundary. Every tenant-scoped row carries a FK to exactly
    one Tenant, and every tenant-scoped query is filtered by it (see
    apps.core.models.TenantScopedManager). The `slug` doubles as the
    subdomain used for tenant resolution in TenantResolutionMiddleware.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        PENDING = "pending", "Pending activation"

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=63, unique=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    class Meta:
        db_table = "tenants_tenant"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:63]
        super().save(*args, **kwargs)

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE and not self.is_deleted


class TenantDomain(TimeStampedModel):
    """Optional extra custom domains mapped to a tenant (beyond `<slug>.<base>`)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="domains")
    domain = models.CharField(max_length=255, unique=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        db_table = "tenants_domain"
