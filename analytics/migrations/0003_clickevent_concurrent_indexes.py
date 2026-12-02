from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    # CREATE/DROP INDEX CONCURRENTLY cannot execute inside a transaction block.
    atomic = False

    dependencies = [
        ('analytics', '0002_clickevent_browser_clickevent_device'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='clickevent',
            index=models.Index(fields=['link', '-timestamp'], name='idx_click_link_ts'),
        ),
        AddIndexConcurrently(
            model_name='clickevent',
            index=models.Index(fields=['-timestamp'], name='idx_click_ts'),
        ),
    ]
