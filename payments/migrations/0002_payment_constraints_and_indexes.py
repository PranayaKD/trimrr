from django.db import migrations, models
from django.db.models.functions import Now


def normalize_empty_payment_ids(apps, schema_editor):
    """Coerce legacy empty razorpay_payment_id strings to NULL before partial unique index."""
    PaymentTransaction = apps.get_model('payments', 'PaymentTransaction')
    PaymentTransaction.objects.filter(razorpay_payment_id='').update(
        razorpay_payment_id=None
    )


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(
            normalize_empty_payment_ids,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AddField(
            model_name='paymenttransaction',
            name='paid_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='paymenttransaction',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, db_default=Now()),
        ),
        migrations.AddField(
            model_name='subscription',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, db_default=Now()),
        ),
        migrations.AddConstraint(
            model_name='subscription',
            constraint=models.CheckConstraint(
                condition=models.Q(plan__in=['free', 'pro']),
                name='chk_subscription_plan',
            ),
        ),
        migrations.AddConstraint(
            model_name='paymenttransaction',
            constraint=models.CheckConstraint(
                condition=models.Q(status__in=['created', 'paid', 'failed']),
                name='chk_payment_status',
            ),
        ),
        migrations.AddConstraint(
            model_name='paymenttransaction',
            constraint=models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='chk_payment_amount_pos',
            ),
        ),
        migrations.AddConstraint(
            model_name='paymenttransaction',
            constraint=models.UniqueConstraint(
                condition=models.Q(razorpay_payment_id__isnull=False) & ~models.Q(razorpay_payment_id=''),
                fields=['razorpay_payment_id'],
                name='uq_payment_razorpay_payment_id',
            ),
        ),
    ]
