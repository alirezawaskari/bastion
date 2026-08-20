from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.billing.services import METRIC_TEAMS, enforce_count_limit
from apps.core.permissions import BelongsToRequestTenant, IsTenantMember, require_permissions
from apps.organizations.models import Team, TeamMembership
from apps.organizations.serializers import TeamMembershipSerializer, TeamSerializer
from apps.users.models import User


class TeamViewSet(viewsets.ModelViewSet):
    """
    Standard CRUD for teams within the current tenant.

    `Team.objects` is a TenantScopedManager, so `get_queryset` is already
    filtered to `request.tenant` — but we filter explicitly again here
    (defense in depth) and additionally enforce `BelongsToRequestTenant` at
    the object level so a team id belonging to another tenant returns 404
    rather than ever reaching a serializer.
    """

    serializer_class = TeamSerializer
    permission_classes = [IsTenantMember, BelongsToRequestTenant]

    def get_queryset(self):
        return (
            Team.objects.filter(tenant=self.request.tenant)
            .annotate(member_count=Count("memberships"))
            .order_by("name")
        )

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [require_permissions("teams.manage")()]
        return super().get_permissions()

    def perform_create(self, serializer):
        current_count = Team.objects.filter(tenant=self.request.tenant).count()
        enforce_count_limit(self.request.tenant, METRIC_TEAMS, current_count)

        team = serializer.save(tenant=self.request.tenant)
        record_event(tenant=self.request.tenant, actor=self.request.user, action="team.created", target=team)

    def perform_destroy(self, instance):
        record_event(
            tenant=self.request.tenant, actor=self.request.user, action="team.deleted", target=instance
        )
        instance.delete()

    @action(detail=True, methods=["get", "post"], url_path="members")
    def members(self, request, pk=None):
        team = self.get_object()
        if request.method == "GET":
            qs = TeamMembership.objects.filter(team=team, tenant=request.tenant).select_related("user")
            return Response(TeamMembershipSerializer(qs, many=True).data)

        if not require_permissions("teams.manage")().has_permission(request, self):
            return Response({"detail": "Not permitted."}, status=status.HTTP_403_FORBIDDEN)
        user_id = request.data.get("user_id")
        user = get_object_or_404(User, pk=user_id, memberships__tenant=request.tenant)
        membership, created = TeamMembership.objects.get_or_create(
            team=team,
            user=user,
            tenant=request.tenant,
            defaults={"is_lead": bool(request.data.get("is_lead"))},
        )
        if not created:
            return Response({"detail": "User is already on this team."}, status=status.HTTP_409_CONFLICT)
        record_event(
            tenant=request.tenant,
            actor=request.user,
            action="team.member_added",
            target=team,
            metadata={"user_id": str(user.id)},
        )
        return Response(TeamMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["delete"], url_path="members/(?P<membership_id>[^/.]+)")
    def remove_member(self, request, pk=None, membership_id=None):
        team = self.get_object()
        membership = get_object_or_404(TeamMembership, id=membership_id, team=team, tenant=request.tenant)
        membership.delete()
        record_event(tenant=request.tenant, actor=request.user, action="team.member_removed", target=team)
        return Response(status=status.HTTP_204_NO_CONTENT)
