"""Management command to check destination health of active shortened links."""

from django.core.management.base import BaseCommand

from core.models import ShortenedLink
from core.services.health import update_link_health


class Command(BaseCommand):
    help = 'Check destination URLs of active shortened links and flag broken (4xx/5xx) targets.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100, help='Max links to check per run')

    def handle(self, *args, **options):
        limit = options['limit']
        links = ShortenedLink.objects.filter(is_active=True).order_by('last_health_check')[:limit]
        checked = 0
        broken = 0
        for link in links:
            update_link_health(link)
            checked += 1
            if link.health_status == 'broken':
                broken += 1
        self.stdout.write(self.style.SUCCESS(f'Checked {checked} links ({broken} broken).'))
