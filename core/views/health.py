"""Health and readiness probe views."""
import logging
import uuid

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger('trimrr.health')


@require_GET
def health_live(request):
    """Liveness probe returning 200 when the application process responds."""
    return JsonResponse({'status': 'ok'}, status=200)


@require_GET
def health_check(request):
    """Readiness probe verifying PostgreSQL connectivity and non-fatal cache health."""
    db_status = 'ok'
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception as exc:
        logger.warning('Database health probe failed: %s', type(exc).__name__)
        db_status = 'unavailable'

    cache_status = 'ok'
    probe_key = f'health_probe_{uuid.uuid4().hex[:8]}'
    try:
        cache.set(probe_key, '1', timeout=5)
        if cache.get(probe_key) != '1':
            cache_status = 'degraded'
        cache.delete(probe_key)
    except Exception as exc:
        logger.warning('Cache health probe failed: %s', type(exc).__name__)
        cache_status = 'unavailable'

    if db_status == 'ok':
        return JsonResponse(
            {'status': 'ok', 'database': db_status, 'cache': cache_status},
            status=200,
        )

    return JsonResponse(
        {'status': 'error', 'database': db_status, 'cache': cache_status},
        status=503,
    )
