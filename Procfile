release: python manage.py migrate --noinput
web: python manage.py collectstatic --noinput && gunicorn trimrrsite.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 2 --timeout 30 --log-file -
worker: celery -A trimrrsite worker --loglevel=info --concurrency=2
