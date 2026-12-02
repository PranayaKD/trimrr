from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    # CREATE/DROP INDEX CONCURRENTLY cannot execute inside a transaction block.
    atomic = False

    dependencies = [
        ('payments', '0002_payment_constraints_and_indexes'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='paymenttransaction',
            index=models.Index(fields=['user', '-created_at'], name='idx_payment_tx_user_created'),
        ),
    ]
