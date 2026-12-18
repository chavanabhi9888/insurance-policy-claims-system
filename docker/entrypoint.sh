#!/bin/sh
set -e
case "$1" in
  web)
    python manage.py migrate --noinput
    python manage.py collectstatic --noinput
    exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} \
      --worker-class gthread --workers "${GUNICORN_WORKERS:-3}" --threads "${GUNICORN_THREADS:-4}" \
      --worker-tmp-dir /dev/shm --max-requests 2000 --max-requests-jitter 200 \
      --timeout 60 ;;
  worker) exec celery -A config worker -l info --concurrency "${CELERY_CONCURRENCY:-2}" ;;
  beat)   exec celery -A config beat -l info --schedule /tmp/celerybeat-schedule ;;
  *)      exec "$@" ;;
esac
