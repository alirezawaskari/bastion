from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.apikeys.hashing import generate_api_key
from apps.apikeys.models import APIKey
from apps.apikeys.serializers import APIKeyCreateSerializer, APIKeySerializer
from apps.audit.services import record_event
from apps.billing.services import METRIC_API_KEYS, enforce_count_limit
from apps.core.permissions import require_permissions


class APIKeyListCreateView(generics.ListCreateAPIView):
    permission_classes = [require_permissions("apikeys.manage")]

    def get_queryset(self):
        return APIKey.objects.filter(tenant=self.request.tenant).order_by("-created_at")

    def get_serializer_class(self):
        return APIKeyCreateSerializer if self.request.method == "POST" else APIKeySerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        current_count = APIKey.objects.filter(tenant=request.tenant, revoked_at__isnull=True).count()
        enforce_count_limit(request.tenant, METRIC_API_KEYS, current_count)

        raw_key, prefix, key_hash = generate_api_key()
        api_key = APIKey.objects.create(
            tenant=request.tenant,
            name=serializer.validated_data["name"],
            prefix=prefix,
            key_hash=key_hash,
            scopes=serializer.validated_data.get("scopes", []),
            expires_at=serializer.validated_data.get("expires_at"),
            created_by=request.user,
        )
        record_event(
            tenant=request.tenant,
            actor=request.user,
            action="apikey.created",
            target=api_key,
            metadata={"name": api_key.name, "prefix": prefix},
        )
        # The raw key is returned exactly once and is unrecoverable afterwards
        # -- only its hash is stored, so losing it means issuing a new key.
        payload = APIKeySerializer(api_key).data
        payload["key"] = raw_key
        return Response(payload, status=status.HTTP_201_CREATED)


class APIKeyRevokeView(APIView):
    permission_classes = [require_permissions("apikeys.manage")]

    def post(self, request, key_id):
        api_key = APIKey.objects.filter(id=key_id, tenant=request.tenant).first()
        if api_key is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        api_key.revoked_at = timezone.now()
        api_key.save(update_fields=["revoked_at"])
        record_event(tenant=request.tenant, actor=request.user, action="apikey.revoked", target=api_key)
        return Response(APIKeySerializer(api_key).data)
