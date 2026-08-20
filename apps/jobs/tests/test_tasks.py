from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.apikeys.models import APIKey
from apps.billing.models import UsageRecord
from apps.core.tenant_context import tenant_context
from apps.jobs.tasks import flush_usage_counters, revoke_expired_api_keys, send_welcome_email


@pytest.mark.django_db
class TestSendWelcomeEmail:
    def test_runs_without_a_wired_up_provider(self, tenant_a):
        # No email provider is configured in this starter kit; the task
        # should still complete cleanly (it only logs today).
        send_welcome_email.run(str(tenant_a["user"].id), tenant_a["tenant"].slug)


@pytest.mark.django_db
class TestFlushUsageCounters:
    def test_persists_a_redis_counter_into_a_usage_record(self, tenant_a):
        tenant = tenant_a["tenant"]
        period_start = timezone.now().date().replace(day=1)
        cache.set(f"usage:{tenant.id}:api_calls:{period_start.isoformat()}", 42)

        updated = flush_usage_counters.run()

        assert updated == 1
        with tenant_context(tenant):
            record = UsageRecord.objects.get(metric="api_calls", period_start=period_start)
        assert record.count == 42

    def test_skips_metrics_with_no_counter_in_cache(self, tenant_a):
        cache.clear()

        updated = flush_usage_counters.run()

        assert updated == 0

    def test_ignores_inactive_tenants(self, tenant_a):
        tenant = tenant_a["tenant"]
        tenant.status = tenant.Status.SUSPENDED
        tenant.save(update_fields=["status"])
        period_start = timezone.now().date().replace(day=1)
        cache.set(f"usage:{tenant.id}:api_calls:{period_start.isoformat()}", 7)

        updated = flush_usage_counters.run()

        assert updated == 0


@pytest.mark.django_db
class TestRevokeExpiredApiKeys:
    def test_revokes_only_expired_unrevoked_keys(self, tenant_a):
        tenant = tenant_a["tenant"]
        with tenant_context(tenant):
            expired = APIKey.objects.create(
                tenant=tenant,
                name="expired",
                prefix="exp1",
                key_hash="a" * 64,
                expires_at=timezone.now() - timedelta(days=1),
            )
            future = APIKey.objects.create(
                tenant=tenant,
                name="future",
                prefix="fut1",
                key_hash="b" * 64,
                expires_at=timezone.now() + timedelta(days=1),
            )
            no_expiry = APIKey.objects.create(
                tenant=tenant, name="no-expiry", prefix="noe1", key_hash="c" * 64
            )

        count = revoke_expired_api_keys.run()

        assert count == 1
        expired.refresh_from_db()
        future.refresh_from_db()
        no_expiry.refresh_from_db()
        assert expired.revoked_at is not None
        assert future.revoked_at is None
        assert no_expiry.revoked_at is None

    def test_already_revoked_keys_are_not_touched_again(self, tenant_a):
        tenant = tenant_a["tenant"]
        revoked_at = timezone.now() - timedelta(days=5)
        with tenant_context(tenant):
            key = APIKey.objects.create(
                tenant=tenant,
                name="already-revoked",
                prefix="rev1",
                key_hash="d" * 64,
                expires_at=timezone.now() - timedelta(days=10),
                revoked_at=revoked_at,
            )

        count = revoke_expired_api_keys.run()

        key.refresh_from_db()
        assert count == 0
        assert key.revoked_at == revoked_at
