from rest_framework import serializers

from apps.billing.models import Plan, Subscription


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = [
            "id",
            "name",
            "slug",
            "price_cents",
            "interval",
            "max_seats",
            "max_teams",
            "max_api_keys",
            "max_monthly_api_calls",
        ]
        read_only_fields = fields


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)

    class Meta:
        model = Subscription
        fields = [
            "id",
            "plan",
            "status",
            "current_period_start",
            "current_period_end",
            "cancel_at_period_end",
        ]
        read_only_fields = fields


class ChangePlanSerializer(serializers.Serializer):
    plan_slug = serializers.SlugField()

    def validate_plan_slug(self, value):
        if not Plan.objects.filter(slug=value, is_active=True).exists():
            raise serializers.ValidationError("Unknown or inactive plan.")
        return value
