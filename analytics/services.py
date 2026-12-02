from datetime import datetime, time, timedelta, timezone as dt_timezone
import logging

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from analytics.models import ClickEvent
from analytics.serializers import ClickSerializer
from core.models import AIUsageLog, MonthlyLinkUsage, ShortenedLink
from payments.models import Subscription

logger = logging.getLogger('trimrr.analytics')

HOME_STATS_CACHE_KEY = 'home_stats:v1'
HOME_STATS_CACHE_TTL = 60
FREE_MONTHLY_LINK_LIMIT = 15


def _safe_cache_get(key: str, default=None):
    try:
        return cache.get(key, default)
    except Exception:
        logger.warning('Analytics cache read failed for key=%s', key)
        return default


def _safe_cache_set(key: str, value, timeout: int = HOME_STATS_CACHE_TTL) -> None:
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        logger.warning('Analytics cache write failed for key=%s', key)


def _format_utc_iso(dt) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(dt_timezone.utc).isoformat().replace('+00:00', 'Z')


def _format_compact_count(count: int) -> str:
    if count >= 1000:
        return f'{count / 1000:.1f}k'
    return str(count)


def _aggregate_dimension(link: ShortenedLink, field_name: str, fallback_label: str) -> list[dict]:
    rows = (
        ClickEvent.objects.filter(link=link)
        .values(field_name)
        .annotate(count=Count('id'))
    )
    counts: dict[str, int] = {}
    for row in rows:
        label = row[field_name] or fallback_label
        counts[label] = counts.get(label, 0) + row['count']
    return [
        {field_name: label, 'count': count}
        for label, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def get_home_stats_summary() -> dict:
    """Return cached 60s global link and 7-day UTC click summary for the home page."""
    cached = _safe_cache_get(HOME_STATS_CACHE_KEY)
    if cached is not None:
        return cached

    link_counts = ShortenedLink.objects.aggregate(
        total_links_count=Count('id'),
        active_links_count=Count('id', filter=Q(is_active=True)),
    )
    total_links_count = link_counts['total_links_count'] or 0
    active_links_count = link_counts['active_links_count'] or 0
    total_clicks_count = ClickEvent.objects.count()

    utc_today = timezone.now().astimezone(dt_timezone.utc).date()
    start_date = utc_today - timedelta(days=6)
    # Use a UTC datetime bound rather than timestamp__date__gte so PostgreSQL uses idx_click_ts.
    utc_start_dt = datetime.combine(start_date, time.min, tzinfo=dt_timezone.utc)

    raw_stats = dict(
        ClickEvent.objects.filter(timestamp__gte=utc_start_dt)
        .annotate(date=TruncDate('timestamp', tzinfo=dt_timezone.utc))
        .values('date')
        .annotate(count=Count('id'))
        .values_list('date', 'count')
    )

    daily_stats = []
    for offset in range(6, -1, -1):
        day = utc_today - timedelta(days=offset)
        daily_stats.append({
            'date': day.isoformat(),
            'count': raw_stats.get(day, 0),
        })

    max_clicks = max((item['count'] for item in daily_stats), default=0) or 1

    summary = {
        'total_links_count': total_links_count,
        'active_links_count': active_links_count,
        'total_clicks_count': total_clicks_count,
        'total_clicks_formatted': _format_compact_count(total_clicks_count),
        'max_clicks': max_clicks,
        'daily_stats': daily_stats,
    }
    _safe_cache_set(HOME_STATS_CACHE_KEY, summary, timeout=HOME_STATS_CACHE_TTL)
    return summary


def get_dashboard_summary(user) -> dict:
    """Return consolidated owner click metrics, subscription tier, and UTC quotas."""
    total_links = ShortenedLink.objects.filter(owner=user, is_active=True).count()

    click_agg = ClickEvent.objects.filter(link__owner=user).aggregate(
        total_clicks=Count('id'),
        unique_visitors=Count('ip_address', distinct=True),
        last_clicked_at=Max('timestamp'),
    )
    total_clicks = click_agg['total_clicks'] or 0
    unique_visitors = click_agg['unique_visitors'] or 0
    last_clicked_dt = click_agg['last_clicked_at']

    if last_clicked_dt is not None:
        last_clicked_utc = last_clicked_dt.astimezone(dt_timezone.utc)
        last_clicked_at = _format_utc_iso(last_clicked_utc)
        last_clicked_str = last_clicked_utc.strftime('%I:%M %p')
        last_clicked_date = last_clicked_utc.strftime('%b %d')
    else:
        last_clicked_at = None
        last_clicked_str = '--'
        last_clicked_date = ''

    now_utc = timezone.now().astimezone(dt_timezone.utc)
    utc_today = now_utc.date()
    utc_month_start = utc_today.replace(day=1)

    sub = Subscription.objects.filter(user=user).first()
    is_pro_active = bool(sub and sub.is_pro_active)
    plan = 'pro' if is_pro_active else 'free'
    current_period_end = _format_utc_iso(sub.current_period_end) if (sub and sub.current_period_end) else None

    monthly_links_used = (
        MonthlyLinkUsage.objects.filter(user=user, utc_month=utc_month_start)
        .values_list('created_count', flat=True)
        .first()
    )
    if monthly_links_used is None:
        monthly_links_used = 0
    monthly_links_limit = None if is_pro_active else FREE_MONTHLY_LINK_LIMIT

    ai_suggestions_used_today = AIUsageLog.objects.filter(
        user=user,
        utc_date=utc_today,
        status__in=['pending', 'success', 'fallback'],
    ).count()
    free_ai_limit = getattr(settings, 'AI_DAILY_LIMIT_FREE', 5)
    pro_ai_limit = getattr(settings, 'AI_DAILY_LIMIT_PRO', 100)
    ai_suggestions_daily_limit = pro_ai_limit if is_pro_active else free_ai_limit

    return {
        'total_links': total_links,
        'total_clicks': total_clicks,
        'unique_visitors': unique_visitors,
        'last_clicked_at': last_clicked_at,
        'last_clicked_str': last_clicked_str,
        'last_clicked_date': last_clicked_date,
        'plan': plan,
        'is_pro_active': is_pro_active,
        'current_period_end': current_period_end,
        'monthly_links_used': monthly_links_used,
        'monthly_links_limit': monthly_links_limit,
        'ai_suggestions_used_today': ai_suggestions_used_today,
        'ai_suggestions_daily_limit': ai_suggestions_daily_limit,
    }


def get_link_analytics(link: ShortenedLink) -> dict:
    """Return bounded per-link click summary, UTC daily chart, breakdowns, and recent 20 events."""
    summary = ClickEvent.objects.filter(link=link).aggregate(
        total_clicks=Count('id'),
        unique_visitors=Count('ip_address', distinct=True),
        last_clicked_at=Max('timestamp'),
    )

    daily_rows = (
        ClickEvent.objects.filter(link=link)
        .annotate(date=TruncDate('timestamp', tzinfo=dt_timezone.utc))
        .values('date')
        .annotate(count=Count('id'))
        .order_by('date')
    )
    clicks_per_day = [
        {
            'date': row['date'].isoformat(),
            'count': row['count'],
        }
        for row in daily_rows
        if row['date'] is not None
    ]

    devices = _aggregate_dimension(link, 'device', 'Other')
    browsers = _aggregate_dimension(link, 'browser', 'Unknown')

    referrer_rows = (
        ClickEvent.objects.filter(link=link)
        .exclude(referrer__isnull=True)
        .exclude(referrer='')
        .values('referrer')
        .annotate(count=Count('id'))
        .order_by('-count', 'referrer')[:10]
    )
    top_referrers = [
        {'referrer': row['referrer'], 'count': row['count']}
        for row in referrer_rows
    ]

    recent_qs = (
        ClickEvent.objects.filter(link=link)
        .order_by('-timestamp')
        .only('timestamp', 'ip_address', 'device', 'browser', 'referrer')[:20]
    )
    recent_clicks = [dict(item) for item in ClickSerializer(recent_qs, many=True).data]

    return {
        'link': {
            'id': link.id,
            'short_code': link.short_code,
            'custom_alias': link.custom_alias,
            'original_url': link.original_url,
            'title': link.title,
            'is_active': link.is_active,
            'expires_at': _format_utc_iso(link.expires_at),
        },
        'total_clicks': summary['total_clicks'] or 0,
        'unique_visitors': summary['unique_visitors'] or 0,
        'last_clicked_at': _format_utc_iso(summary['last_clicked_at']),
        'clicks_per_day': clicks_per_day,
        'devices': devices,
        'browsers': browsers,
        'top_referrers': top_referrers,
        'recent_clicks': recent_clicks,
    }
