"""Isolated pytest settings pinned to local PostgreSQL 17 and deterministic in-process backends."""
import os
from decouple import config
from .settings import *  # noqa: F401, F403

DEBUG = False
SECRET_KEY = os.environ.get(
    'TEST_SECRET_KEY',
    'test-only-trimrr-pytest-signing-key-0123456789abcdef0123456789',
)

ALLOWED_HOSTS = ['testserver', '127.0.0.1', 'localhost']
CSRF_TRUSTED_ORIGINS = ['http://testserver', 'http://127.0.0.1', 'http://localhost']

SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# Override base DATABASES so pytest never touches remote Render DATABASE_URL in .env.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('LOCAL_DB_NAME', default='app_trimrr_dev'),
        'USER': config('LOCAL_DB_USER', default='postgres'),
        'PASSWORD': config('LOCAL_DB_PASSWORD', default=''),
        'HOST': config('LOCAL_DB_HOST', default='127.0.0.1'),
        'PORT': config('LOCAL_DB_PORT', default='5432'),
        'CONN_MAX_AGE': 600,
        'CONN_HEALTH_CHECKS': True,
        'TEST': {
            'NAME': config('LOCAL_DB_TEST_NAME', default='app_trimrr_test'),
        },
    }
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'trimrr-test',
    }
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

RATELIMIT_ENABLE = False
SILENCED_SYSTEM_CHECKS = ['django_ratelimit.E003', 'django_ratelimit.W001']

AI_FETCH_METADATA = False
GEMINI_API_KEY = ''
PUBLIC_BASE_URL = 'http://testserver'

RAZORPAY_KEY_ID = ''
RAZORPAY_KEY_SECRET = ''
RAZORPAY_WEBHOOK_SECRET = ''
