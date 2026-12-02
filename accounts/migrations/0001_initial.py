import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Length, Trim


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='APIKey',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100)),
                ('prefix', models.CharField(max_length=20, unique=True)),
                ('key_hash', models.CharField(max_length=64, unique=True)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('last_used_at', models.DateTimeField(blank=True, null=True)),
                ('revoked_at', models.DateTimeField(blank=True, null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='api_keys', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='PasswordResetToken',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token_hash', models.CharField(max_length=64, unique=True)),
                ('expires_at', models.DateTimeField()),
                ('used_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='password_reset_tokens', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddIndex(
            model_name='apikey',
            index=models.Index(fields=['owner', 'is_active', '-created_at'], name='idx_apikey_owner_act_crt'),
        ),
        migrations.AddConstraint(
            model_name='apikey',
            constraint=models.CheckConstraint(
                condition=models.Func(
                    Length(Trim('name')),
                    template='(%(expressions)s > 0)',
                    output_field=models.BooleanField(),
                ),
                name='chk_apikey_name_nonblank',
            ),
        ),
        migrations.AddConstraint(
            model_name='apikey',
            constraint=models.CheckConstraint(
                condition=models.Func(
                    Length('key_hash'),
                    template='(%(expressions)s = 64)',
                    output_field=models.BooleanField(),
                ),
                name='chk_apikey_key_hash_len',
            ),
        ),
        migrations.AddConstraint(
            model_name='apikey',
            constraint=models.CheckConstraint(
                condition=~models.Q(is_active=True, revoked_at__isnull=False),
                name='chk_apikey_active_revoked',
            ),
        ),
        migrations.AddIndex(
            model_name='passwordresettoken',
            index=models.Index(fields=['user', 'used_at'], name='idx_pwdreset_user_used'),
        ),
        migrations.AddConstraint(
            model_name='passwordresettoken',
            constraint=models.CheckConstraint(
                condition=models.Func(
                    Length('token_hash'),
                    template='(%(expressions)s = 64)',
                    output_field=models.BooleanField(),
                ),
                name='chk_pwdreset_token_hash_len',
            ),
        ),
        migrations.AddConstraint(
            model_name='passwordresettoken',
            constraint=models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F('created_at')),
                name='chk_pwdreset_expires_after_created',
            ),
        ),
    ]
