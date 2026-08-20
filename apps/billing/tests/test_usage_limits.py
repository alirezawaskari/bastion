import pytest

from apps.billing.models import Plan


def _set_plan(tenant, **plan_kwargs):
    """Point the tenant's existing subscription (created by the tenant_a/
    tenant_b fixtures) at a fresh plan with the given limits."""
    plan = Plan.objects.create(name="Starter", slug=f"starter-{tenant.slug}", **plan_kwargs)
    subscription = tenant.subscription
    subscription.plan = plan
    subscription.save(update_fields=["plan"])
    return plan


@pytest.mark.django_db
class TestUsageLimits:
    def test_team_creation_blocked_once_plan_limit_reached(self, tenant_a, client_a):
        _set_plan(tenant_a["tenant"], max_teams=1)

        first = client_a.post("/api/v1/orgs/teams/", {"name": "Team One"}, format="json")
        assert first.status_code == 201

        second = client_a.post("/api/v1/orgs/teams/", {"name": "Team Two"}, format="json")
        assert second.status_code == 402
        assert second.json()["metric"] == "teams"

    def test_no_subscription_blocks_metered_actions(self, tenant_a, client_a):
        # Remove the fixture's default subscription entirely -> no usable
        # plan -> every metered action is blocked, never silently unlimited.
        tenant_a["tenant"].subscription.delete(hard=True)

        response = client_a.post("/api/v1/orgs/teams/", {"name": "Team One"}, format="json")
        assert response.status_code == 402

    def test_second_tenant_has_independent_limit_counter(self, tenant_a, tenant_b, client_a, client_b):
        _set_plan(tenant_a["tenant"], max_teams=1)
        _set_plan(tenant_b["tenant"], max_teams=1)

        assert client_a.post("/api/v1/orgs/teams/", {"name": "A1"}, format="json").status_code == 201
        # Tenant A being at its limit must not affect tenant B's own counter.
        assert client_b.post("/api/v1/orgs/teams/", {"name": "B1"}, format="json").status_code == 201
        assert client_a.post("/api/v1/orgs/teams/", {"name": "A2"}, format="json").status_code == 402
