from datetime import date

from django.core.cache import cache
from django.utils import timezone

METRIC_API_CALLS = "api_calls"
METRIC_SEATS = "seats"
METRIC_TEAMS = "teams"
METRIC_API_KEYS = "api_keys"


class UsageLimitExceeded(Exception):
    def __init__(self, metric: str, limit: int):
        self.metric = metric
        self.limit = limit
        super().__init__(f"Usage limit exceeded for '{metric}' (limit={limit})")


def _period_key(tenant_id, metric: str, period: date | None = None) -> str:
    period = period or timezone.now().date().replace(day=1)
    return f"usage:{tenant_id}:{metric}:{period.isoformat()}"


def increment_usage(tenant, metric: str, amount: int = 1) -> int:
    """Atomically increments a Redis counter for `metric` in the current
    billing period and returns the new total. Cheap enough to call on every
    request (see apps.billing.middleware / DRF throttle-adjacent usage)."""
    key = _period_key(tenant.id, metric)
    try:
        return cache.incr(key, amount)
    except ValueError:
        cache.add(key, amount, timeout=60 * 60 * 24 * 40)
        return amount


def get_usage(tenant, metric: str) -> int:
    return cache.get(_period_key(tenant.id, metric), 0)


def enforce_limit(tenant, metric: str, limit: int, amount: int = 1) -> int:
    """Increments usage and raises UsageLimitExceeded if the tenant's plan
    limit (0 = unlimited) would be exceeded. Call *before* performing the
    metered action so a rejected request doesn't still count against quota
    inconsistently — callers that need strict pre-check semantics should
    call `get_usage` first instead."""
    if limit and get_usage(tenant, metric) >= limit:
        raise UsageLimitExceeded(metric, limit)
    return increment_usage(tenant, metric, amount)


def enforce_count_limit(tenant, metric: str, current_count: int) -> None:
    """
    Raises UsageLimitExceeded if creating one more of `metric` would
    breach the tenant's plan, or if the tenant has no usable subscription
    at all. Used for point-in-time counts (seats, teams, api_keys) as
    opposed to per-period counters (api_calls, handled by enforce_limit).
    """
    limits = current_plan_limits(tenant)
    if limits is None:
        raise UsageLimitExceeded(metric, 0)
    limit = limits.get(metric, 0)
    if limit and current_count >= limit:
        raise UsageLimitExceeded(metric, limit)


def current_plan_limits(tenant) -> dict | None:
    """
    Returns the tenant's per-metric caps, or None if there is no usable
    subscription at all. None is deliberately distinct from a dict of
    zeros: a 0 *within* a plan means "unlimited" (see Plan model), so
    collapsing "no subscription" into the same zero would accidentally
    grant unlimited usage to tenants who haven't picked a plan yet.
    Callers must treat None as "block the metered action", not "no limit".
    """
    subscription = getattr(tenant, "subscription", None)
    if subscription is None or not subscription.is_usable:
        return None
    plan = subscription.plan
    return {
        "seats": plan.max_seats,
        "teams": plan.max_teams,
        "api_keys": plan.max_api_keys,
        "api_calls": plan.max_monthly_api_calls,
    }
