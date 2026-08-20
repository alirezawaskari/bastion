import uuid

from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self):
        return self.filter(deleted_at__isnull=True)

    def dead(self):
        return self.filter(deleted_at__isnull=False)

    def delete(self):
        return super().update(deleted_at=models.functions.Now())

    def hard_delete(self):
        return super().delete()


class SoftDeleteManager(models.Manager):
    """Default manager excludes soft-deleted rows. Use `all_objects` to see everything."""

    def get_queryset(self):
        return SoftDeleteQuerySet(self.model, using=self._db).alive()


class AllObjectsManager(models.Manager):
    def get_queryset(self):
        return SoftDeleteQuerySet(self.model, using=self._db)


class SoftDeleteModel(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False, hard=False):
        if hard:
            return super().delete(using=using, keep_parents=keep_parents)
        from django.utils import timezone

        self.deleted_at = timezone.now()
        self.save(update_fields=["deleted_at"])
        return None

    def restore(self):
        self.deleted_at = None
        self.save(update_fields=["deleted_at"])

    @property
    def is_deleted(self):
        return self.deleted_at is not None


class UUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TenantScopedQuerySet(SoftDeleteQuerySet):
    def for_tenant(self, tenant):
        return self.filter(tenant=tenant)


class TenantScopedManager(SoftDeleteManager):
    """
    Every query through this manager is automatically scoped to the tenant
    bound to the current request/thread. This is the primary defense against
    cross-tenant data leakage (IDOR-by-omission): a developer who forgets to
    filter by tenant explicitly still cannot see another tenant's rows,
    because the manager refuses to return unscoped results once a tenant
    context has been set.
    """

    def get_queryset(self):
        from apps.core.tenant_context import get_current_tenant

        qs = TenantScopedQuerySet(self.model, using=self._db).alive()
        tenant = get_current_tenant()
        if tenant is None:
            # Fail closed: no bound tenant context means no rows, never
            # "all tenants' rows". Code that legitimately needs to operate
            # across tenants (management commands, Celery beat tasks) must
            # use `unscoped_objects` explicitly instead of relying on this
            # manager silently returning everything.
            return qs.none()
        return qs.filter(tenant=tenant)


class TenantScopedAllObjectsManager(models.Manager):
    """Escape hatch for tenant-aware maintenance tasks (e.g. Celery beat, admin tools).
    Never expose this manager through request-facing views."""

    def get_queryset(self):
        return TenantScopedQuerySet(self.model, using=self._db)


class TenantScopedModel(UUIDModel, TimeStampedModel, SoftDeleteModel):
    """
    Base class for every domain model that belongs to a single tenant.
    Concrete subclasses must declare:

        tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="...")

    `objects` is tenant-scoped automatically; `all_objects` is not and must
    only be used from trusted, tenant-agnostic code paths.
    """

    objects = TenantScopedManager()  # type: ignore[misc]
    unscoped_objects = TenantScopedAllObjectsManager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        from apps.core.tenant_context import get_current_tenant

        tenant = get_current_tenant()
        if tenant is not None and getattr(self, "tenant_id", None) is None:
            self.tenant_id = tenant.id
        super().save(*args, **kwargs)
