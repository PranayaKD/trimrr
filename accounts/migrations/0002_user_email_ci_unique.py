from django.conf import settings
from django.db import migrations


def normalize_and_check_user_emails(apps, schema_editor):
    """Fail with non-PII user IDs on CI duplicates, then normalize non-empty emails."""
    app_label, model_name = settings.AUTH_USER_MODEL.split('.')
    User = apps.get_model(app_label, model_name)
    table = schema_editor.quote_name(User._meta.db_table)

    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT ARRAY_AGG(id ORDER BY id) AS user_ids
            FROM {table}
            WHERE BTRIM(email) <> ''
            GROUP BY LOWER(BTRIM(email))
            HAVING COUNT(*) > 1
            """
        )
        duplicates = cursor.fetchall()
        if duplicates:
            conflict_groups = [f"ids={row[0]}" for row in duplicates]
            raise RuntimeError(
                f"Cannot create case-insensitive unique email index on {User._meta.db_table}; "
                "duplicate emails found for user groups: " + ", ".join(conflict_groups)
            )

        cursor.execute(
            f"""
            UPDATE {table}
            SET email = LOWER(BTRIM(email))
            WHERE email <> LOWER(BTRIM(email))
            """
        )


class Migration(migrations.Migration):
    # CREATE/DROP INDEX CONCURRENTLY cannot execute inside a transaction block.
    atomic = False

    dependencies = [
        ('accounts', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(
            normalize_and_check_user_emails,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.RunSQL(
            sql=(
                "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS "
                "idx_auth_user_email_ci_unique "
                "ON auth_user (LOWER(email)) WHERE email <> '';"
            ),
            reverse_sql="DROP INDEX CONCURRENTLY IF EXISTS idx_auth_user_email_ci_unique;",
        ),
    ]
