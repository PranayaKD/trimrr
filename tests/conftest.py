"""Shared PostgreSQL 17 test fixtures for Trimrr test and AI evaluation suites."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.services import create_api_key
from core.models import ShortenedLink
from payments.models import Subscription


@pytest.fixture(autouse=True)
def clear_cache_autouse():
    """Ensure LocMemCache rate-limit and redirect keys do not leak across tests."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def user_factory(db):
    """Create a user with an initialized Free or Pro subscription row."""
    User = get_user_model()
    counter = {'idx': 0}

    def _create_user(
        username=None,
        email=None,
        password='StrongTestPassword!99',
        is_pro=False,
        expired_pro=False,
    ):
        counter['idx'] += 1
        idx = counter['idx']
        uname = username or f'user_{idx}'
        mail = (email if email is not None else f'{uname}@example.com').lower()
        user = User.objects.create_user(username=uname, email=mail, password=password)

        if is_pro:
            now = timezone.now()
            Subscription.objects.update_or_create(
                user=user,
                defaults={
                    'plan': 'pro',
                    'is_active': True,
                    'current_period_start': now - timedelta(days=1),
                    'current_period_end': now + timedelta(days=364),
                },
            )
        elif expired_pro:
            now = timezone.now()
            Subscription.objects.update_or_create(
                user=user,
                defaults={
                    'plan': 'pro',
                    'is_active': True,
                    'current_period_start': now - timedelta(days=400),
                    'current_period_end': now - timedelta(days=35),
                },
            )
        else:
            Subscription.objects.update_or_create(
                user=user,
                defaults={'plan': 'free', 'is_active': True, 'current_period_end': None},
            )
        return user

    return _create_user


@pytest.fixture
def user_free(user_factory):
    return user_factory(username='free_tester', email='free_tester@example.com')


@pytest.fixture
def user_pro(user_factory):
    return user_factory(username='pro_tester', email='pro_tester@example.com', is_pro=True)


@pytest.fixture
def user_expired_pro(user_factory):
    return user_factory(
        username='expired_pro_tester',
        email='expired_pro_tester@example.com',
        expired_pro=True,
    )


@pytest.fixture
def jwt_headers():
    """Build Authorization Bearer header for a given user."""
    def _build(user):
        token = RefreshToken.for_user(user).access_token
        return {'HTTP_AUTHORIZATION': f'Bearer {str(token)}'}

    return _build


@pytest.fixture
def api_key_factory(db):
    """Create an APIKey record and return (api_key_obj, raw_secret)."""
    def _create(user, name='Test Key'):
        return create_api_key(user, name)

    return _create


@pytest.fixture
def link_factory(db):
    """Persist a ShortenedLink row with sensible defaults."""
    def _create(
        owner=None,
        original_url='https://example.org/docs',
        short_code=None,
        custom_alias=None,
        title='',
        is_active=True,
        expires_at=None,
    ):
        code = short_code or ShortenedLink.generate_code()
        return ShortenedLink.objects.create(
            owner=owner,
            original_url=original_url,
            short_code=code,
            custom_alias=custom_alias,
            title=title,
            is_active=is_active,
            expires_at=expires_at,
        )

    return _create
