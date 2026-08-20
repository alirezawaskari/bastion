from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.billing.models import Plan, Subscription
from apps.rbac.permission_registry import OWNER
from apps.rbac.services import seed_default_roles
from apps.tenants.models import Tenant
from apps.users.models import TenantMembership, User


@pytest.fixture
def api_client():
    return APIClient()


def _make_tenant_with_owner(slug: str, email: str):
    tenant = Tenant.objects.create(name=slug.title(), slug=slug, status=Tenant.Status.ACTIVE)
    roles = seed_default_roles(tenant)
    user = User.objects.create_user(email=email, password="Sup3r-Secret-Pw!")
    membership = TenantMembership.objects.create(user=user, tenant=tenant, role=roles[OWNER], is_active=True)

    # A generous default plan so tests exercising unrelated features aren't
    # incidentally blocked by billing limits; tests that specifically
    # exercise limit enforcement attach their own tighter Subscription.
    plan = Plan.objects.create(
        name="Test Plan",
        slug=f"test-plan-{slug}",
        max_seats=100,
        max_teams=100,
        max_api_keys=100,
        max_monthly_api_calls=1_000_000,
    )
    Subscription.objects.create(
        tenant=tenant,
        plan=plan,
        status=Subscription.Status.ACTIVE,
        current_period_start=timezone.now(),
        current_period_end=timezone.now() + timedelta(days=30),
    )
    return tenant, user, membership


@pytest.fixture
def tenant_a(db):
    tenant, user, membership = _make_tenant_with_owner("tenant-a", "owner@tenant-a.test")
    return {"tenant": tenant, "user": user, "membership": membership}


@pytest.fixture
def tenant_b(db):
    tenant, user, membership = _make_tenant_with_owner("tenant-b", "owner@tenant-b.test")
    return {"tenant": tenant, "user": user, "membership": membership}


def authed_client(tenant_ctx, tenant):
    """An APIClient authenticated as `tenant_ctx`'s user, scoped to `tenant`
    via the X-Tenant-ID header. Used to simulate both legitimate requests
    (tenant == tenant_ctx's own tenant) and cross-tenant attack attempts
    (tenant belongs to someone else)."""
    client = APIClient()
    client.force_authenticate(user=tenant_ctx["user"])
    client.credentials(HTTP_X_TENANT_ID=str(tenant.slug))
    return client


@pytest.fixture
def client_a(tenant_a):
    return authed_client(tenant_a, tenant_a["tenant"])


@pytest.fixture
def client_b(tenant_b):
    return authed_client(tenant_b, tenant_b["tenant"])
