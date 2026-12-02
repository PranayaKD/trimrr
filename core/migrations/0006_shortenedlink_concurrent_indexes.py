from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    # CREATE/DROP INDEX CONCURRENTLY cannot execute inside a transaction block.
    atomic = False

    dependencies = [
        ('core', '0005_usage_logs_and_link_constraints'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='shortenedlink',
            index=models.Index(fields=['custom_alias', 'is_active'], name='idx_core_link_alias_active'),
        ),
        AddIndexConcurrently(
            model_name='shortenedlink',
            index=models.Index(fields=['owner', 'is_active', '-created_at'], name='idx_core_link_owner_act_crt'),
        ),
        AddIndexConcurrently(
            model_name='shortenedlink',
            index=models.Index(fields=['owner', 'created_at'], name='idx_core_link_owner_created'),
        ),
    ]
