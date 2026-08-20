import pytest
from django.test import RequestFactory

from apps.audit.models import AuditLog
from apps.audit.services import record_event
from apps.core.tenant_context import tenant_context


@pytest.mark.django_db
class TestRecordEvent:
    def test_writes_a_row_with_the_given_action_and_actor(self, tenant_a):
        tenant = tenant_a["tenant"]
        user = tenant_a["user"]

        with tenant_context(tenant):
            log = record_event(tenant=tenant, actor=user, action="team.created")

        assert log.pk is not None
        assert log.tenant_id == tenant.id
        assert log.actor_id == user.id
        assert log.action == "team.created"

    def test_target_type_and_id_are_derived_from_the_target_object(self, tenant_a):
        tenant = tenant_a["tenant"]

        with tenant_context(tenant):
            log = record_event(tenant=tenant, actor=tenant_a["user"], action="team.created", target=tenant)

        assert log.target_type == "Tenant"
        assert log.target_id == str(tenant.pk)

    def test_no_target_leaves_target_fields_blank(self, tenant_a):
        tenant = tenant_a["tenant"]

        with tenant_context(tenant):
            log = record_event(tenant=tenant, actor=tenant_a["user"], action="tenant.settings_viewed")

        assert log.target_type == ""
        assert log.target_id == ""

    def test_actor_without_a_pk_is_stored_as_null(self, tenant_a):
        tenant = tenant_a["tenant"]

        with tenant_context(tenant):
            log = record_event(tenant=tenant, actor=None, action="system.job_ran")

        assert log.actor_id is None

    def test_request_populates_ip_and_user_agent(self, tenant_a):
        tenant = tenant_a["tenant"]
        request = RequestFactory().post(
            "/", REMOTE_ADDR="203.0.113.5", HTTP_USER_AGENT="pytest-client/1.0"
        )

        with tenant_context(tenant):
            log = record_event(
                tenant=tenant, actor=tenant_a["user"], action="apikey.created", request=request
            )

        assert log.ip_address == "203.0.113.5"
        assert log.user_agent == "pytest-client/1.0"

    def test_x_forwarded_for_takes_precedence_over_remote_addr(self, tenant_a):
        tenant = tenant_a["tenant"]
        request = RequestFactory().post(
            "/",
            REMOTE_ADDR="10.0.0.1",
            HTTP_X_FORWARDED_FOR="203.0.113.9, 10.0.0.1",
        )

        with tenant_context(tenant):
            log = record_event(tenant=tenant, actor=tenant_a["user"], action="apikey.created", request=request)

        assert log.ip_address == "203.0.113.9"

    def test_events_are_scoped_to_their_tenant(self, tenant_a, tenant_b):
        with tenant_context(tenant_a["tenant"]):
            record_event(tenant=tenant_a["tenant"], actor=tenant_a["user"], action="team.created")
        with tenant_context(tenant_b["tenant"]):
            record_event(tenant=tenant_b["tenant"], actor=tenant_b["user"], action="team.created")

        with tenant_context(tenant_a["tenant"]):
            assert AuditLog.objects.count() == 1
