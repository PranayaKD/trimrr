"""Local Windows/developer settings isolated from remote .env database credentials."""
import os
from decouple import config
from .settings import *  # noqa: F401, F403

DEBUG = True

if not SECRET_KEY or SECRET_KEY == 'django-insecure-default-key':
    SECRET_KEY = 'local-dev-only-insecure-key-not-for-production'

ALLOWED_HOSTS = ['127.0.0.1', 'localhost', 'testserver']
CSRF_TRUSTED_ORIGINS = ['http://127.0.0.1:8000', 'http://localhost:8000']

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

# Override base DATABASES so local runs never connect to remote Render DATABASE_URL in .env.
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
    }
}

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
PUBLIC_BASE_URL = config('PUBLIC_BASE_URL', default='http://127.0.0.1:8000').rstrip('/')
AI_FETCH_METADATA = config('AI_FETCH_METADATA', default=False, cast=bool)
