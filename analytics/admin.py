from django.contrib import admin
from analytics.models import ClickEvent


@admin.register(ClickEvent)
class ClickEventAdmin(admin.ModelAdmin):
    list_display = ('link', 'device', 'browser', 'ip_address', 'timestamp')
    list_filter = ('device', 'browser', 'timestamp')
    search_fields = ('link__short_code', 'link__custom_alias', 'referrer')
    readonly_fields = ('timestamp',)
