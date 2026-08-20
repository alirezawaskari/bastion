import pytest
from rest_framework.test import APIClient

from apps.apikeys.hashing import hash_api_key
from apps.apikeys.models import APIKey
from apps.billing.models import Plan
from apps.core.tenant_context import tenant_context


def _set_key_limit(tenant, max_api_keys):
    plan = Plan.objects.create(name="Pro", slug=f"pro-{tenant.slug}", max_api_keys=max_api_keys)
    subscription = tenant.subscription
    subscription.plan = plan
    subscription.save(update_fields=["plan"])


@pytest.mark.django_db
class TestAPIKeyLifecycle:
    def test_key_is_returned_once_and_never_stored_in_plaintext(self, tenant_a, client_a):
        _set_key_limit(tenant_a["tenant"], 5)

        response = client_a.post("/api/v1/keys/", {"name": "CI key"}, format="json")
        assert response.status_code == 201
        raw_key = response.json()["key"]
        assert raw_key.startswith("bk_")

        with tenant_context(tenant_a["tenant"]):
            stored = APIKey.objects.get(prefix=response.json()["prefix"])
        assert stored.key_hash == hash_api_key(raw_key)
        assert raw_key not in stored.key_hash

        listing = client_a.get("/api/v1/keys/")
        assert "key" not in listing.json()["results"][0]

    def test_revoked_key_can_no_longer_authenticate(self, tenant_a, client_a):
        _set_key_limit(tenant_a["tenant"], 5)
        created = client_a.post("/api/v1/keys/", {"name": "CI key"}, format="json").json()
        raw_key = created["key"]

        revoke = client_a.post(f"/api/v1/keys/{created['id']}/revoke/")
        assert revoke.status_code == 200

        client = APIClient()
        client.credentials(HTTP_X_API_KEY=raw_key)
        response = client.get("/api/v1/orgs/teams/")
        assert response.status_code == 401

    def test_garbage_key_is_rejected(self):
        client = APIClient()
        client.credentials(HTTP_X_API_KEY="bk_totally-not-a-real-key")
        response = client.get("/api/v1/orgs/teams/")
        assert response.status_code == 401
