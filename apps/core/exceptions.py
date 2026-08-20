import logging

from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


class TenantMismatchError(Exception):
    """Raised when code attempts to touch a row belonging to a different tenant
    than the one bound in the current request context."""


def tenant_aware_exception_handler(exc, context):
    from apps.billing.services import UsageLimitExceeded

    if isinstance(exc, UsageLimitExceeded):
        from rest_framework.response import Response

        return Response(
            {"detail": f"Plan limit reached for '{exc.metric}'.", "metric": exc.metric, "limit": exc.limit},
            status=402,
        )

    response = exception_handler(exc, context)

    if isinstance(exc, TenantMismatchError):
        request = context.get("request")
        logger.warning(
            "tenant_mismatch_blocked",
            extra={
                "path": getattr(request, "path", None),
                "user_id": getattr(getattr(request, "user", None), "id", None),
            },
        )
        from rest_framework.response import Response

        return Response({"detail": "Not found."}, status=404)

    return response
