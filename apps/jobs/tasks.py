import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_welcome_email(self, user_id: str, tenant_slug: str):
    """
    Demo background job showing the pattern used for any outbound
    notification: enqueue from the request/response cycle, do the slow work
    (rendering, calling an email provider) off the request thread, retry on
    transient failure. No real provider is wired up in this starter kit —
    replace the log line with your ESP client call.
    """
    logger.info("welcome_email_sent", extra={"user_id": user_id, "tenant_slug": tenant_slug})


@shared_task
def flush_usage_counters():
    """
    Periodic (Celery beat) task: reads Redis usage counters written by
    apps.billing.services.increment_usage and persists them into
    UsageRecord rows so usage survives a cache eviction and can be queried
    /reported on without touching Redis.
    """
    from apps.billing.models import UsageRecord
    from apps.tenants.models import Tenant

    period_start = timezone.now().date().replace(day=1)
    metrics = ["api_calls", "seats", "teams", "api_keys"]
    updated = 0

    for tenant in Tenant.objects.filter(status=Tenant.Status.ACTIVE):
        for metric in metrics:
            key = f"usage:{tenant.id}:{metric}:{period_start.isoformat()}"
            count = cache.get(key)
            if count is None:
                continue
            UsageRecord.unscoped_objects.update_or_create(
                tenant=tenant, metric=metric, period_start=period_start, defaults={"count": count}
            )
            updated += 1

    logger.info("usage_counters_flushed", extra={"records_updated": updated})
    return updated


@shared_task
def revoke_expired_api_keys():
    """Periodic cleanup: marks expired-but-not-yet-revoked API keys as
    revoked so `is_valid` checks stay cheap (a straight equality on
    `revoked_at IS NOT NULL` instead of also comparing `expires_at` in every
    authentication request)."""
    from apps.apikeys.models import APIKey

    expired = APIKey.unscoped_objects.filter(expires_at__lte=timezone.now(), revoked_at__isnull=True)
    count = expired.update(revoked_at=timezone.now())
    logger.info("expired_api_keys_revoked", extra={"count": count})
    return count
