from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.core.permissions import IsTenantMember, require_permissions
from apps.tenants.serializers import TenantSerializer, TenantSettingsUpdateSerializer


class CurrentTenantView(APIView):
    """
    Reads/updates the tenant bound to the current request context
    (resolved by subdomain / X-Tenant-ID header + membership check in
    TenantResolutionMiddleware). Deliberately does NOT accept a tenant id
    in the URL or body — that would open an IDOR vector where a caller
    supplies another tenant's id and, if any check were missed, edits data
    that isn't theirs. There is exactly one tenant a request can act on:
    the one it was authenticated into.
    """

    permission_classes = [IsTenantMember]

    def get(self, request):
        return Response(TenantSerializer(request.tenant).data)

    def patch(self, request):
        self.check_permissions(request)
        if not require_permissions("tenant.manage_settings")().has_permission(request, self):
            return Response({"detail": "Not permitted."}, status=403)
        serializer = TenantSettingsUpdateSerializer(request.tenant, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_event(
            tenant=request.tenant,
            actor=request.user,
            action="tenant.settings_updated",
            target=request.tenant,
            metadata={"fields": list(request.data.keys())},
        )
        return Response(TenantSerializer(request.tenant).data)
