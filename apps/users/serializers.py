from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from apps.rbac.permission_registry import OWNER
from apps.rbac.services import seed_default_roles
from apps.tenants.models import Tenant
from apps.users.models import TenantMembership, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "full_name", "is_verified", "created_at"]
        read_only_fields = fields


class TenantSignupSerializer(serializers.Serializer):
    """Creates a brand-new Tenant plus its first User (as Owner) atomically."""

    tenant_name = serializers.CharField(max_length=255)
    tenant_slug = serializers.SlugField(max_length=63)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_tenant_slug(self, value):
        if Tenant.objects.filter(slug=value).exists():
            raise serializers.ValidationError("This tenant identifier is already taken.")
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    @transaction.atomic
    def create(self, validated_data):
        tenant = Tenant.objects.create(
            name=validated_data["tenant_name"],
            slug=validated_data["tenant_slug"],
            status=Tenant.Status.ACTIVE,
        )
        roles = seed_default_roles(tenant)
        user = User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
        )
        membership = TenantMembership.objects.create(
            user=user, tenant=tenant, role=roles[OWNER], is_active=True
        )
        return {"tenant": tenant, "user": user, "membership": membership}


class MembershipSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    role: serializers.SlugRelatedField = serializers.SlugRelatedField(slug_field="slug", read_only=True)

    class Meta:
        model = TenantMembership
        fields = ["id", "user", "role", "is_active", "joined_at"]
        read_only_fields = fields


class InviteMemberSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role_slug = serializers.SlugField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
