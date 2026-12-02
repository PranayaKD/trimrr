import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Now


def backfill_monthly_link_usage(apps, schema_editor):
    """Backfill immutable UTC monthly counts from existing authenticated ShortenedLink rows."""
    ShortenedLink = apps.get_model('core', 'ShortenedLink')
    MonthlyLinkUsage = apps.get_model('core', 'MonthlyLinkUsage')
    link_table = schema_editor.quote_name(ShortenedLink._meta.db_table)
    usage_table = schema_editor.quote_name(MonthlyLinkUsage._meta.db_table)

    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            f"""
            INSERT INTO {usage_table} (user_id, utc_month, created_count, updated_at)
            SELECT
                owner_id,
                DATE_TRUNC('month', created_at AT TIME ZONE 'UTC')::date AS utc_month,
                COUNT(*)::integer AS created_count,
                NOW() AS updated_at
            FROM {link_table}
            WHERE owner_id IS NOT NULL
            GROUP BY owner_id, DATE_TRUNC('month', created_at AT TIME ZONE 'UTC')::date
            ON CONFLICT (user_id, utc_month) DO UPDATE
            SET created_count = EXCLUDED.created_count,
                updated_at = NOW()
            """
        )


def normalize_empty_custom_aliases(apps, schema_editor):
    """Coerce legacy empty custom_alias strings to NULL before adding CHECK constraint."""
    ShortenedLink = apps.get_model('core', 'ShortenedLink')
    ShortenedLink.objects.filter(custom_alias='').update(custom_alias=None)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_remove_is_archived'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AIUsageLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('utc_date', models.DateField()),
                ('model', models.CharField(default='pending', max_length=100)),
                ('prompt_tokens', models.IntegerField(default=0)),
                ('output_tokens', models.IntegerField(default=0)),
                ('total_tokens', models.IntegerField(default=0)),
                ('latency_ms', models.IntegerField(default=0)),
                ('fallback_used', models.BooleanField(default=False)),
                ('status', models.CharField(default='pending', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='ai_usage_logs', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddIndex(
            model_name='aiusagelog',
            index=models.Index(fields=['user', 'utc_date'], name='idx_aiusage_user_utcdate'),
        ),
        migrations.AddIndex(
            model_name='aiusagelog',
            index=models.Index(fields=['utc_date', 'status'], name='idx_aiusage_utcdate_status'),
        ),
        migrations.AddConstraint(
            model_name='aiusagelog',
            constraint=models.CheckConstraint(condition=models.Q(prompt_tokens__gte=0), name='chk_aiusage_prompt_tokens_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='aiusagelog',
            constraint=models.CheckConstraint(condition=models.Q(output_tokens__gte=0), name='chk_aiusage_output_tokens_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='aiusagelog',
            constraint=models.CheckConstraint(condition=models.Q(total_tokens__gte=0), name='chk_aiusage_total_tokens_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='aiusagelog',
            constraint=models.CheckConstraint(condition=models.Q(latency_ms__gte=0), name='chk_aiusage_latency_ms_nonneg'),
        ),
        migrations.AddConstraint(
            model_name='aiusagelog',
            constraint=models.CheckConstraint(condition=models.Q(status__in=['pending', 'success', 'fallback', 'failed']), name='chk_aiusage_status'),
        ),
        migrations.CreateModel(
            name='MonthlyLinkUsage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('utc_month', models.DateField()),
                ('created_count', models.IntegerField(default=0)),
                ('updated_at', models.DateTimeField(auto_now=True, db_default=Now())),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='monthly_link_usage', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='monthlylinkusage',
            constraint=models.UniqueConstraint(fields=['user', 'utc_month'], name='uq_core_monthlylinkusage_user_month'),
        ),
        migrations.AddConstraint(
            model_name='monthlylinkusage',
            constraint=models.CheckConstraint(condition=models.Q(utc_month__day=1), name='chk_monthlylinkusage_day_1'),
        ),
        migrations.AddConstraint(
            model_name='monthlylinkusage',
            constraint=models.CheckConstraint(condition=models.Q(created_count__gte=0), name='chk_monthlylinkusage_count_nonneg'),
        ),
        migrations.RunPython(
            backfill_monthly_link_usage,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.RunPython(
            normalize_empty_custom_aliases,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE core_shortenedlink "
                        "ADD CONSTRAINT chk_shortlink_custom_alias_nonempty "
                        "CHECK (custom_alias IS NULL OR custom_alias <> '') NOT VALID;"
                    ),
                    reverse_sql=(
                        "ALTER TABLE core_shortenedlink "
                        "DROP CONSTRAINT IF EXISTS chk_shortlink_custom_alias_nonempty;"
                    ),
                ),
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE core_shortenedlink "
                        "VALIDATE CONSTRAINT chk_shortlink_custom_alias_nonempty;"
                    ),
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.AddConstraint(
                    model_name='shortenedlink',
                    constraint=models.CheckConstraint(
                        condition=models.Q(custom_alias__isnull=True) | ~models.Q(custom_alias=''),
                        name='chk_shortlink_custom_alias_nonempty',
                    ),
                ),
            ],
        ),
    ]
