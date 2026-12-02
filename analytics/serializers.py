from rest_framework import serializers

from .models import ClickEvent


class ClickSerializer(serializers.ModelSerializer):
    """Read-only click telemetry serializer excluding deferred GeoIP fields."""

    class Meta:
        model = ClickEvent
        fields = ['timestamp', 'ip_address', 'device', 'browser', 'referrer']
        read_only_fields = fields
