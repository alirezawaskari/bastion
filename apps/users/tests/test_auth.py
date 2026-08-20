import pytest
from rest_framework.test import APIClient

from apps.users.models import TenantMembership, User


@pytest.mark.django_db
class TestSignup:
    def test_signup_creates_tenant_owner_and_tokens(self):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/signup/",
            {
                "tenant_name": "New Co",
                "tenant_slug": "newco",
                "email": "founder@newco.test",
                "password": "Str0ng-Passw0rd!",
            },
            format="json",
        )
        assert response.status_code == 201
        body = response.json()
        assert body["tenant"]["slug"] == "newco"
        assert "access" in body and "refresh" in body

        user = User.objects.get(email="founder@newco.test")
        membership = TenantMembership.objects.get(user=user)
        assert membership.role.slug == "owner"

    def test_signup_rejects_duplicate_slug(self, tenant_a):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/signup/",
            {
                "tenant_name": "Dup",
                "tenant_slug": tenant_a["tenant"].slug,
                "email": "someone@else.test",
                "password": "Str0ng-Passw0rd!",
            },
            format="json",
        )
        assert response.status_code == 400

    def test_signup_rejects_weak_password(self):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/signup/",
            {
                "tenant_name": "Weak Co",
                "tenant_slug": "weakco",
                "email": "weak@weakco.test",
                "password": "123",
            },
            format="json",
        )
        assert response.status_code == 400


@pytest.mark.django_db
class TestLoginAndTokenRotation:
    def test_login_returns_access_and_refresh(self, tenant_a):
        client = APIClient()
        response = client.post(
            "/api/v1/auth/login/",
            {"email": tenant_a["user"].email, "password": "Sup3r-Secret-Pw!"},
            format="json",
        )
        assert response.status_code == 200
        assert "access" in response.json()
        assert "refresh" in response.json()

    def test_refresh_rotates_and_blacklists_old_token(self, tenant_a):
        client = APIClient()
        login = client.post(
            "/api/v1/auth/login/",
            {"email": tenant_a["user"].email, "password": "Sup3r-Secret-Pw!"},
            format="json",
        ).json()

        refresh_1 = login["refresh"]
        refreshed = client.post("/api/v1/auth/refresh/", {"refresh": refresh_1}, format="json")
        assert refreshed.status_code == 200
        refresh_2 = refreshed.json()["refresh"]
        assert refresh_2 != refresh_1

        # The rotated-out token must now be blacklisted and unusable.
        reused = client.post("/api/v1/auth/refresh/", {"refresh": refresh_1}, format="json")
        assert reused.status_code == 401

    def test_logout_blacklists_refresh_token(self, tenant_a):
        client = APIClient()
        login = client.post(
            "/api/v1/auth/login/",
            {"email": tenant_a["user"].email, "password": "Sup3r-Secret-Pw!"},
            format="json",
        ).json()

        logout = client.post("/api/v1/auth/logout/", {"refresh": login["refresh"]}, format="json")
        assert logout.status_code == 205

        reused = client.post("/api/v1/auth/refresh/", {"refresh": login["refresh"]}, format="json")
        assert reused.status_code == 401


@pytest.mark.django_db
class TestPasswordStorage:
    def test_password_is_never_stored_in_plaintext(self, tenant_a):
        user = tenant_a["user"]
        assert user.password != "Sup3r-Secret-Pw!"
        assert "$" in user.password  # hasher$salt$hash -- never the raw password
