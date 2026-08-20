import pytest

from apps.rbac.models import Permission, Role
from apps.rbac.permission_registry import ADMIN, MEMBER, OWNER, PERMISSIONS, READ_ONLY
from apps.rbac.services import seed_default_roles, sync_permission_registry
from apps.tenants.models import Tenant


@pytest.mark.django_db
class TestSyncPermissionRegistry:
    def test_creates_every_codename_in_the_registry(self):
        sync_permission_registry()
        assert set(Permission.objects.values_list("codename", flat=True)) == set(PERMISSIONS)

    def test_is_idempotent_and_updates_descriptions_in_place(self):
        sync_permission_registry()
        perm = Permission.objects.get(codename="members.invite")
        perm.description = "stale description"
        perm.save()

        sync_permission_registry()

        perm.refresh_from_db()
        assert perm.description == PERMISSIONS["members.invite"]
        assert Permission.objects.filter(codename="members.invite").count() == 1


@pytest.mark.django_db
class TestSeedDefaultRoles:
    def test_creates_the_four_system_roles_for_a_new_tenant(self):
        tenant = Tenant.objects.create(name="Acme", slug="acme", status=Tenant.Status.ACTIVE)

        roles = seed_default_roles(tenant)

        assert set(roles) == {OWNER, ADMIN, MEMBER, READ_ONLY}
        assert Role.objects.filter(tenant=tenant, is_system=True).count() == 4

    def test_owner_gets_every_permission_and_read_only_gets_none(self):
        tenant = Tenant.objects.create(name="Acme", slug="acme", status=Tenant.Status.ACTIVE)

        roles = seed_default_roles(tenant)

        owner_codenames = set(roles[OWNER].permissions.values_list("codename", flat=True))
        assert owner_codenames == set(PERMISSIONS)
        assert roles[READ_ONLY].permissions.count() == 0

    def test_is_safe_to_call_twice_for_the_same_tenant(self):
        tenant = Tenant.objects.create(name="Acme", slug="acme", status=Tenant.Status.ACTIVE)

        seed_default_roles(tenant)
        seed_default_roles(tenant)

        assert Role.objects.filter(tenant=tenant, slug=OWNER).count() == 1

    def test_roles_are_scoped_to_their_own_tenant(self):
        tenant_a = Tenant.objects.create(name="A", slug="a", status=Tenant.Status.ACTIVE)
        tenant_b = Tenant.objects.create(name="B", slug="b", status=Tenant.Status.ACTIVE)

        roles_a = seed_default_roles(tenant_a)
        seed_default_roles(tenant_b)

        assert roles_a[OWNER].tenant_id == tenant_a.id
        assert Role.objects.filter(tenant=tenant_b, slug=OWNER).exists()
        assert not Role.objects.filter(tenant=tenant_a, slug=OWNER).exclude(tenant=tenant_a).exists()


@pytest.mark.django_db
class TestRoleHasPermission:
    def test_true_for_a_granted_permission(self):
        tenant = Tenant.objects.create(name="Acme", slug="acme", status=Tenant.Status.ACTIVE)
        roles = seed_default_roles(tenant)

        assert roles[ADMIN].has_permission("teams.manage") is True

    def test_false_for_a_permission_not_granted_to_the_role(self):
        tenant = Tenant.objects.create(name="Acme", slug="acme", status=Tenant.Status.ACTIVE)
        roles = seed_default_roles(tenant)

        assert roles[MEMBER].has_permission("tenant.manage_settings") is False
