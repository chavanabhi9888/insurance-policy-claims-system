# Deployment

These steps have been rehearsed only with the production Compose override on a local machine
(it boots healthy and redirects HTTP to HTTPS). They have not been run on AWS or Render.

## AWS EC2 (recommended: everything on one host)

1. Launch Ubuntu 24.04, at least 2 vCPU / 4 GB (Kafka needs the memory), 30 GB disk.
   Security group: 443 and 80 from anywhere, 22 from your IP only.
2. Install Docker Engine and the Compose plugin; clone the repository.
3. `cp .env.example .env`, then set:
   - `DJANGO_SECRET_KEY` (50+ random characters), `DJANGO_ALLOWED_HOSTS=your.domain`
   - `DJANGO_CSRF_TRUSTED_ORIGINS=https://your.domain`
   - `POSTGRES_PASSWORD`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
   - `PAYMENTS_ALLOW_MOCK=false`, `PAYMENTS_ALLOW_SIMULATION=false`, `NGINX_PORT=80`
   - `EMAIL_HOST` and credentials, `SENTRY_DSN`
4. TLS. Production settings redirect HTTP to HTTPS, so terminate TLS in front of Nginx. With an
   Application Load Balancer and ACM certificate, forward to port 80 and change `docker/nginx/proxy.inc`:
   - `proxy_set_header X-Forwarded-Proto $http_x_forwarded_proto;`
   - `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;` and set `NUM_PROXIES=2`

   Without those two changes you get a redirect loop, and all clients share one throttle bucket.
5. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`
6. `docker compose exec web python manage.py createsuperuser`, then load rates through the admin or API.
   `seed_data` deliberately refuses to run in production, so load the catalogue with:
   `docker compose exec web python manage.py shell -c "from apps.products.catalogue import load_catalogue; load_catalogue()"`
   and the commission rules with `apps.commissions.catalogue.load_commission_rules`.
7. In Razorpay, add the webhook `https://your.domain/api/v1/payments/webhook/razorpay` for
   `payment.captured` and `payment.failed`.

**Operations**
- Backups: `docker compose exec -T db pg_dump -U insurance insurance | gzip > backup.sql.gz` on a cron,
  copied off the host. Back up the `media` volume too.
- Monitor `/health/`, Sentry, unpublished rows in `events_outboxevent`, and `PENDING` refunds.
- Run exactly one `beat` container.
- For more than one host, move to RDS, ElastiCache, MSK, and object storage for media.

## Render (limited)

A Render disk cannot be shared between services, and the worker writes the PDFs the web service serves.
Until media moves to object storage, run web, worker and beat in one instance with one persistent disk.
Render has no managed Kafka: point `KAFKA_BOOTSTRAP_SERVERS` at an external broker (SASL settings would
need adding to `apps/events/publishers.py`). `EVENT_PUBLISHER=memory` **discards** events after marking them
published. Use managed Postgres (`DATABASE_URL`) and Redis (`REDIS_URL`, `CELERY_BROKER_URL`).
