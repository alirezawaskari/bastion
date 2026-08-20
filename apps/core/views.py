from django.db import connection
from django.http import JsonResponse


def healthz(request):
    """Liveness/readiness probe: confirms the process can talk to Postgres.
    Deliberately excluded from api_v1_urls -- unauthenticated by design,
    since this is what the container runtime and load balancer poll."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error"}, status=503)
    return JsonResponse({"status": "ok"})
