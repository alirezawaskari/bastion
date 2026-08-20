"""
The single most important test file in this repository.

Every test here proves, from a different angle, that Tenant A can never
see, modify, or infer the existence of Tenant B's data:

  * at the ORM/manager level (TenantScopedManager filtering)
  * at the HTTP API level (list/retrieve/update/delete across tenants)
  * via a forged X-Tenant-ID header on a valid JWT for a different tenant
  * via a leaked/guessed object id (IDOR) for a resource in another tenant
  * via an API key scoped to one tenant being pointed at another
  * across every tenant-scoped domain model exposed by the API

If any of these tests fail, tenant isolation is broken.
"""

import pytest

from apps.apikeys.hashing import generate_api_key
from apps.apikeys.models import APIKey
from apps.audit.models import AuditLog
from apps.core.tenant_context import tenant_context
from apps.organizations.models import Team


@pytest.mark.django_db
class TestManagerLevelIsolation:
    """The TenantScopedManager must never return rows outside the tenant
    bound to the current context, even when queried with no explicit
    tenant filter in the calling code."""

    def test_default_manager_only_sees_active_tenant(self, tenant_a, tenant_b):
        with tenant_context(tenant_a["tenant"]):
            Team.objects.create(tenant=tenant_a["tenant"], name="Engineering")
        with tenant_context(tenant_b["tenant"]):
            Team.objects.create(tenant=tenant_b["tenant"], name="Sales")

        with tenant_context(tenant_a["tenant"]):
            names = set(Team.objects.values_list("name", flat=True))
        assert names == {"Engineering"}

        with tenant_context(tenant_b["tenant"]):
            names = set(Team.objects.values_list("name", flat=True))
        assert names == {"Sales"}

    def test_no_tenant_context_returns_nothing(self, tenant_a):
        with tenant_context(tenant_a["tenant"]):
            Team.objects.create(tenant=tenant_a["tenant"], name="Engineering")

        # Outside any tenant context (e.g. a bug forgot to enter one), the
        # scoped manager must fail closed -- return nothing -- not fail open.
        assert list(Team.objects.all()) == []

    def test_get_across_tenant_raises_does_not_exist(self, tenant_a, tenant_b):
        with tenant_context(tenant_a["tenant"]):
            team = Team.objects.create(tenant=tenant_a["tenant"], name="Engineering")

        with tenant_context(tenant_b["tenant"]):
            with pytest.raises(Team.DoesNotExist):
                Team.objects.get(pk=team.pk)


@pytest.mark.django_db
class TestTeamAPIIsolation:
    def test_tenant_b_cannot_list_tenant_a_teams(self, tenant_a, tenant_b, client_a, client_b):
        with tenant_context(tenant_a["tenant"]):
            Team.objects.create(tenant=tenant_a["tenant"], name="Alpha Squad")

        response = client_b.get("/api/v1/orgs/teams/")
        assert response.status_code == 200
        names = [t["name"] for t in response.json()["results"]]
        assert "Alpha Squad" not in names
        assert names == []

    def test_tenant_b_cannot_retrieve_tenant_a_team_by_id(self, tenant_a, tenant_b, client_b):
        with tenant_context(tenant_a["tenant"]):
            team = Team.objects.create(tenant=tenant_a["tenant"], name="Alpha Squad")

        response = client_b.get(f"/api/v1/orgs/teams/{team.id}/")
        # 404, never 403 or 200: existence of another tenant's object must
        # not be revealed by a different status code (avoids IDOR
        # enumeration of valid ids belonging to other tenants).
        assert response.status_code == 404

    def test_tenant_b_cannot_update_tenant_a_team(self, tenant_a, tenant_b, client_b):
        with tenant_context(tenant_a["tenant"]):
            team = Team.objects.create(tenant=tenant_a["tenant"], name="Alpha Squad")

        response = client_b.patch(f"/api/v1/orgs/teams/{team.id}/", {"name": "Pwned"}, format="json")
        assert response.status_code == 404

        with tenant_context(tenant_a["tenant"]):
            team.refresh_from_db()
        assert team.name == "Alpha Squad"

    def test_tenant_b_cannot_delete_tenant_a_team(self, tenant_a, tenant_b, client_b):
        with tenant_context(tenant_a["tenant"]):
            team = Team.objects.create(tenant=tenant_a["tenant"], name="Alpha Squad")

        response = client_b.delete(f"/api/v1/orgs/teams/{team.id}/")
        assert response.status_code == 404

        with tenant_context(tenant_a["tenant"]):
            assert Team.objects.filter(pk=team.pk).exists()

    def test_tenant_a_can_manage_its_own_team(self, tenant_a, client_a):
        response = client_a.post("/api/v1/orgs/teams/", {"name": "Own Team"}, format="json")
        assert response.status_code == 201


@pytest.mark.django_db
class TestForgedTenantHeaderIsolation:
    """A user authenticated with a perfectly valid JWT for Tenant A must be
    rejected -- not silently rescoped -- if they present Tenant B's
    identifier in X-Tenant-ID, because IsTenantMember checks *membership*,
    not just that the tenant id resolves to something real."""

    def test_valid_user_forging_other_tenant_header_is_rejected(self, tenant_a, tenant_b, client_a):
        client_a.credentials(HTTP_X_TENANT_ID=str(tenant_b["tenant"].slug))
        response = client_a.get("/api/v1/orgs/teams/")
        assert response.status_code == 403

    def test_valid_user_forging_other_tenant_header_cannot_read_members(self, tenant_a, tenant_b, client_a):
        client_a.credentials(HTTP_X_TENANT_ID=str(tenant_b["tenant"].slug))
        response = client_a.get("/api/v1/auth/members/")
        assert response.status_code == 403

    def test_unrelated_authenticated_user_cannot_join_by_slug_guess(self, tenant_a, tenant_b, client_a):
        # Even knowing tenant B's slug is not enough; you need an active
        # membership row, which only tenant B's invite flow can create.
        client_a.credentials(HTTP_X_TENANT_ID=tenant_b["tenant"].slug)
        response = client_a.get("/api/v1/tenants/current/")
        assert response.status_code == 403


@pytest.mark.django_db
class TestAPIKeyIsolation:
    def test_api_key_ignores_forged_tenant_header_and_stays_scoped_to_its_own_tenant(
        self, tenant_a, tenant_b
    ):
        from rest_framework.test import APIClient

        raw_key, prefix, key_hash = generate_api_key()
        with tenant_context(tenant_a["tenant"]):
            APIKey.objects.create(
                tenant=tenant_a["tenant"],
                name="ci-key",
                prefix=prefix,
                key_hash=key_hash,
                created_by=tenant_a["user"],
            )
        with tenant_context(tenant_b["tenant"]):
            Team.objects.create(tenant=tenant_b["tenant"], name="B Secret Team")

        client = APIClient()
        # Attacker tries to use tenant A's API key while explicitly asking
        # for tenant B's data via the tenant header. Tenant resolution
        # prioritizes the API key's own tenant over any header, so the
        # forged header is silently ignored rather than trusted.
        client.credentials(HTTP_X_API_KEY=raw_key, HTTP_X_TENANT_ID=str(tenant_b["tenant"].slug))
        response = client.get("/api/v1/orgs/teams/")
        assert response.status_code == 200
        names = [t["name"] for t in response.json()["results"]]
        assert "B Secret Team" not in names

    def test_api_key_resolves_its_own_tenant_correctly(self, tenant_a):
        from rest_framework.test import APIClient

        raw_key, prefix, key_hash = generate_api_key()
        with tenant_context(tenant_a["tenant"]):
            APIKey.objects.create(
                tenant=tenant_a["tenant"],
                name="ci-key",
                prefix=prefix,
                key_hash=key_hash,
                created_by=tenant_a["user"],
            )

        client = APIClient()
        client.credentials(HTTP_X_API_KEY=raw_key)
        response = client.get("/api/v1/orgs/teams/")
        assert response.status_code == 200


@pytest.mark.django_db
class TestAuditLogIsolation:
    def test_tenant_b_cannot_read_tenant_a_audit_log(self, tenant_a, tenant_b, client_a, client_b):
        with tenant_context(tenant_a["tenant"]):
            AuditLog.objects.create(
                tenant=tenant_a["tenant"], actor=tenant_a["user"], action="secret.event", metadata={}
            )

        response = client_b.get("/api/v1/audit-logs/")
        assert response.status_code == 200
        actions = [row["action"] for row in response.json()["results"]]
        assert "secret.event" not in actions

    def test_tenant_a_sees_its_own_audit_log(self, tenant_a, client_a):
        with tenant_context(tenant_a["tenant"]):
            AuditLog.objects.create(
                tenant=tenant_a["tenant"], actor=tenant_a["user"], action="own.event", metadata={}
            )

        response = client_a.get("/api/v1/audit-logs/")
        assert response.status_code == 200
        actions = [row["action"] for row in response.json()["results"]]
        assert "own.event" in actions


@pytest.mark.django_db
class TestMembershipIsolation:
    def test_tenant_b_owner_not_listed_in_tenant_a_members(self, tenant_a, tenant_b, client_a):
        response = client_a.get("/api/v1/auth/members/")
        assert response.status_code == 200
        emails = [m["user"]["email"] for m in response.json()["results"]]
        assert tenant_b["user"].email not in emails
        assert tenant_a["user"].email in emails
