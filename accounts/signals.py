"""Account signal handlers."""
import logging

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from payments.models import Subscription

logger = logging.getLogger('trimrr.accounts')
User = get_user_model()


@receiver(post_save, sender=User)
def handle_new_user(sender, instance, created, **kwargs):
    """Provision a default free subscription row for newly created users."""
    if not created:
        return
    try:
        Subscription.objects.get_or_create(user=instance, defaults={'plan': 'free'})
    except Exception:
        logger.exception(
            'Error creating default subscription for user_id=%s',
            instance.pk,
        )
