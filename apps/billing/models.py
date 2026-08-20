from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel, UUIDModel


class Plan(UUIDModel, TimeStampedModel):
    """
    Global subscription plan catalogue (not tenant-scoped — every tenant
    picks from the same set of plans). Limits of 0 mean "unlimited".
    """

    class Interval(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        ANNUAL = "annual", "Annual"

    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True)
    price_cents = models.PositiveIntegerField(default=0)
    interval = models.CharField(max_length=20, choices=Interval.choices, default=Interval.MONTHLY)
    is_active = models.BooleanField(default=True)

    max_seats = models.PositiveIntegerField(default=5)
    max_teams = models.PositiveIntegerField(default=3)
    max_api_keys = models.PositiveIntegerField(default=2)
    max_monthly_api_calls = models.PositiveIntegerField(default=10_000)

    class Meta:
        db_table = "billing_plan"
        ordering = ["price_cents"]

    def __str__(self):
        return self.name


class Subscription(TenantScopedModel):
    """One active subscription per tenant, tracked here rather than solely
    in the payment processor so limit enforcement never depends on a live
    call to an external API."""

    class Status(models.TextChoices):
        TRIALING = "trialing", "Trialing"
        ACTIVE = "active", "Active"
        PAST_DUE = "past_due", "Past due"
        CANCELED = "canceled", "Canceled"

    tenant = models.OneToOneField("tenants.Tenant", on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TRIALING)
    current_period_start = models.DateTimeField()
    current_period_end = models.DateTimeField()
    cancel_at_period_end = models.BooleanField(default=False)
    external_provider_id = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "billing_subscription"

    def __str__(self):
        return f"{self.tenant.slug}: {self.plan.slug} ({self.status})"

    @property
    def is_usable(self) -> bool:
        return self.status in (self.Status.TRIALING, self.Status.ACTIVE)


class UsageRecord(TenantScopedModel):
    """
    Durable, periodic snapshot of usage per metric per billing period.
    Real-time counting happens in Redis (apps.billing.services) for speed;
    apps.jobs.tasks.flush_usage_counters persists it here so usage survives
    a cache flush and can be reported on / billed from.
    """

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="usage_records")
    metric = models.CharField(max_length=50, db_index=True)
    period_start = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "billing_usage_record"
        unique_together = ("tenant", "metric", "period_start")
        ordering = ["-period_start"]
