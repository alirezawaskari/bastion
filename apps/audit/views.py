from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics
from rest_framework.filters import OrderingFilter

from apps.audit.models import AuditLog
from apps.audit.serializers import AuditLogSerializer
from apps.core.permissions import require_permissions


class AuditLogListView(generics.ListAPIView):
    """Read-only, tenant-scoped audit trail. AuditLog.objects is already
    tenant-filtered by TenantScopedManager; get_queryset re-asserts the
    filter explicitly so the guarantee holds even if the manager changes."""

    serializer_class = AuditLogSerializer
    permission_classes = [require_permissions("audit.view")]
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ["action", "target_type"]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return AuditLog.objects.filter(tenant=self.request.tenant).select_related("actor")
