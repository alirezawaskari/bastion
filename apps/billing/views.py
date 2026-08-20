from django.utils import timezone
from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.billing.models import Plan
from apps.billing.serializers import ChangePlanSerializer, PlanSerializer, SubscriptionSerializer
from apps.billing.services import current_plan_limits, get_usage
from apps.core.permissions import require_permissions


class PlanListView(generics.ListAPIView):
    """Public catalogue — not tenant-scoped, no auth required."""

    queryset = Plan.objects.filter(is_active=True)
    serializer_class = PlanSerializer
    permission_classes = [permissions.AllowAny]


class CurrentSubscriptionView(APIView):
    permission_classes = [require_permissions("billing.view")]

    def get(self, request):
        subscription = getattr(request.tenant, "subscription", None)
        if subscription is None:
            return Response({"detail": "No subscription for this tenant."}, status=404)
        return Response(SubscriptionSerializer(subscription).data)


class ChangePlanView(APIView):
    permission_classes = [require_permissions("billing.manage")]

    def post(self, request):
        serializer = ChangePlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = Plan.objects.get(slug=serializer.validated_data["plan_slug"], is_active=True)

        subscription = getattr(request.tenant, "subscription", None)
        if subscription is None:
            from apps.billing.models import Subscription

            subscription = Subscription.objects.create(
                tenant=request.tenant,
                plan=plan,
                status=Subscription.Status.ACTIVE,
                current_period_start=timezone.now(),
                current_period_end=timezone.now() + timezone.timedelta(days=30),
            )
        else:
            subscription.plan = plan
            subscription.status = subscription.Status.ACTIVE
            subscription.save(update_fields=["plan", "status"])

        record_event(
            tenant=request.tenant,
            actor=request.user,
            action="billing.plan_changed",
            target=subscription,
            metadata={"plan": plan.slug},
        )
        return Response(SubscriptionSerializer(subscription).data)


class UsageSummaryView(APIView):
    permission_classes = [require_permissions("billing.view")]

    def get(self, request):
        limits = current_plan_limits(request.tenant)
        if limits is None:
            return Response({"limits": None, "usage": {}, "detail": "No active subscription."})
        usage = {metric: get_usage(request.tenant, metric) for metric in limits}
        return Response({"limits": limits, "usage": usage})
