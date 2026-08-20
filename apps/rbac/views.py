from rest_framework import generics

from apps.rbac.models import Role
from apps.rbac.serializers import RoleSerializer


class RoleListView(generics.ListAPIView):
    """Roles available within the currently resolved tenant."""

    serializer_class = RoleSerializer

    def get_queryset(self):
        return Role.objects.filter(tenant=self.request.tenant).prefetch_related("permissions")
