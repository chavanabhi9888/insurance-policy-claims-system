import logging

from django.conf import settings
from django.db import connection
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def check_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def check_redis() -> None:
    import redis

    redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2).ping()


def check_kafka() -> None:
    from kafka import KafkaAdminClient

    client = KafkaAdminClient(
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
        request_timeout_ms=3000,
        api_version_auto_timeout_ms=3000,
    )
    client.close()


def liveness(_request):
    """Process is up. Used by container health checks."""
    return JsonResponse({"status": "ok"})


def readiness(_request):
    """Dependencies are reachable. Returns 503 if any check fails."""
    checks = {"database": check_database, "redis": check_redis}
    if settings.EVENT_PUBLISHER == "kafka":
        checks["kafka"] = check_kafka
    results = {}
    for name, check in checks.items():
        try:
            check()
            results[name] = "ok"
        except Exception:
            logger.exception("health check failed", extra={"dependency": name})
            results[name] = "error"
    healthy = all(value == "ok" for value in results.values())
    return JsonResponse(
        {"status": "ok" if healthy else "degraded", "checks": results}, status=200 if healthy else 503
    )
