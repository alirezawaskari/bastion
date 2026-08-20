from rest_framework import serializers

from apps.apikeys.models import APIKey
from apps.rbac.permission_registry import PERMISSIONS


class APIKeySerializer(serializers.ModelSerializer):
    class Meta:
        model = APIKey
        fields = ["id", "name", "prefix", "scopes", "last_used_at", "expires_at", "revoked_at", "created_at"]
        read_only_fields = fields


class APIKeyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    scopes = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_scopes(self, value):
        unknown = set(value) - set(PERMISSIONS.keys())
        if unknown:
            raise serializers.ValidationError(f"Unknown permission codenames: {sorted(unknown)}")
        return value
