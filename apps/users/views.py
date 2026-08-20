import secrets
import string

from django.db import transaction
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.audit.services import record_event
from apps.billing.services import METRIC_SEATS, enforce_count_limit
from apps.core.permissions import IsTenantMember, require_permissions
from apps.core.throttling import AuthEndpointThrottle
from apps.rbac.models import Role
from apps.users.models import TenantMembership, User
from apps.users.serializers import (
    InviteMemberSerializer,
    MembershipSerializer,
    TenantSignupSerializer,
    UserSerializer,
)


class SignupView(generics.CreateAPIView):
    """Public endpoint: provisions a new tenant and its owner account."""

    serializer_class = TenantSignupSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthEndpointThrottle]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        tenant, user = result["tenant"], result["user"]

        record_event(
            tenant=tenant,
            actor=user,
            action="tenant.created",
            target=tenant,
            metadata={"tenant_slug": tenant.slug},
        )

        from apps.jobs.tasks import send_welcome_email

        send_welcome_email.delay(str(user.id), tenant.slug)

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "tenant": {"id": str(tenant.id), "name": tenant.name, "slug": tenant.slug},
                "user": UserSerializer(user).data,
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(TokenObtainPairView):
    """Thin wrapper over SimpleJWT's obtain-pair view so it shares the
    stricter auth throttle scope and a single place to extend claims later."""

    throttle_classes = [AuthEndpointThrottle]


class RefreshView(TokenRefreshView):
    """Refresh tokens rotate on every use (SIMPLE_JWT.ROTATE_REFRESH_TOKENS)
    and the old token is blacklisted (BLACKLIST_AFTER_ROTATION), so a stolen
    refresh token is only useful once before it's invalidated."""

    throttle_classes = [AuthEndpointThrottle]


class LogoutView(APIView):
    """
    Blacklists the presented refresh token, immediately revoking it.
    Deliberately AllowAny: possession of a valid, unexpired refresh token
    *is* the credential here, mirroring how the refresh endpoint itself
    works. Requiring a still-valid access token too would make it
    impossible to log out once the short-lived access token has expired.
    """

    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request):
        token = request.data.get("refresh")
        if not token:
            return Response({"detail": "refresh token is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            RefreshToken(token).blacklist()
        except TokenError:
            return Response(
                {"detail": "invalid or already revoked token"}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response(status=status.HTTP_205_RESET_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class MembershipListView(generics.ListAPIView):
    """Members of the *currently resolved tenant only* — the queryset is
    filtered explicitly (not just via a manager) as a second guardrail."""

    serializer_class = MembershipSerializer
    permission_classes = [IsTenantMember]

    def get_queryset(self):
        return (
            TenantMembership.objects.filter(tenant=self.request.tenant, is_active=True)
            .select_related("user", "role")
            .order_by("joined_at")
        )


class InviteMemberView(APIView):
    permission_classes = [require_permissions("members.invite")]

    @transaction.atomic
    def post(self, request):
        serializer = InviteMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        tenant = request.tenant
        role = Role.objects.filter(tenant=tenant, slug=data["role_slug"]).first()
        if role is None:
            return Response({"detail": "Unknown role for this tenant."}, status=status.HTTP_400_BAD_REQUEST)

        current_seats = TenantMembership.objects.filter(tenant=tenant, is_active=True).count()
        enforce_count_limit(tenant, METRIC_SEATS, current_seats)

        user = User.objects.filter(email__iexact=data["email"]).first()
        created = user is None
        if created:
            user = User.objects.create(
                email=data["email"].lower(),
                first_name=data.get("first_name", ""),
                last_name=data.get("last_name", ""),
            )
            temp_password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))
            user.set_password(temp_password)
            user.save(update_fields=["password"])

        membership, membership_created = TenantMembership.objects.get_or_create(
            user=user, tenant=tenant, defaults={"role": role, "invited_by": request.user}
        )
        if not membership_created:
            return Response(
                {"detail": "User is already a member of this tenant."}, status=status.HTTP_409_CONFLICT
            )

        record_event(
            tenant=tenant,
            actor=request.user,
            action="member.invited",
            target=user,
            metadata={"role": role.slug, "invited_email": user.email},
        )
        return Response(MembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class RemoveMemberView(APIView):
    permission_classes = [require_permissions("members.remove")]

    def delete(self, request, membership_id):
        membership = TenantMembership.objects.filter(id=membership_id, tenant=request.tenant).first()
        if membership is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        record_event(
            tenant=request.tenant,
            actor=request.user,
            action="member.removed",
            target=membership.user,
            metadata={"membership_id": str(membership.id)},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
