import logging
import time

logger = logging.getLogger("audit.request")


class RequestAuditMiddleware:
    """
    Structured access log for every request: method, path, status, latency,
    resolved tenant, and actor. This is a lightweight operational log
    (useful for intrusion detection and debugging) and is distinct from the
    business-level AuditLog table written by apps.audit.services.record_event,
    which records discrete domain events, not raw HTTP traffic.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = (time.monotonic() - start) * 1000

        tenant = getattr(request, "tenant", None)
        user = getattr(request, "user", None)

        if tenant is not None and request.path.startswith("/api/") and request.method != "OPTIONS":
            from apps.billing.services import METRIC_API_CALLS, increment_usage

            increment_usage(tenant, METRIC_API_CALLS)
        logger.info(
            "request_completed",
            extra={
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "duration_ms": round(duration_ms, 2),
                "tenant_id": str(tenant.id) if tenant else None,
                "user_id": str(user.id) if user and getattr(user, "is_authenticated", False) else None,
            },
        )
        return response
