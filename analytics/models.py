from django.db import models
from core.models import ShortenedLink


class ClickEvent(models.Model):
    link = models.ForeignKey(ShortenedLink, on_delete=models.CASCADE, related_name='clicks')
    timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    device = models.CharField(max_length=50, null=True, blank=True)
    browser = models.CharField(max_length=50, null=True, blank=True)
    referrer = models.URLField(max_length=2048, null=True, blank=True)
    source = models.CharField(max_length=16, default='link')
    # Legacy nullable columns retained for schema backward compatibility (GeoIP deferred).
    country = models.CharField(max_length=100, null=True, blank=True)
    city = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['link', '-timestamp'], name='idx_click_link_ts'),
            models.Index(fields=['-timestamp'], name='idx_click_ts'),
        ]

    def __str__(self):
        return f"Click on {self.link.short_code} at {self.timestamp}"
