from datetime import timedelta
from pathlib import Path

from celery.schedules import crontab

from .env import database_config, env_bool, env_int, env_list, env_str

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = env_str("DJANGO_SECRET_KEY", "insecure-development-only-key")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

LOCAL_APPS = [
    "apps.common",
    "apps.accounts",
    "apps.products",
    "apps.quotes",
    "apps.notifications",
    "apps.payments",
    "apps.policies",
    "apps.claims",
    "apps.endorsements",
    "apps.renewals",
    "apps.commissions",
    "apps.events",
    "apps.fraud",
    "apps.reports",
    "apps.web",
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "rest_framework_simplejwt.token_blacklist",
    "guardian",
    "simple_history",
    *LOCAL_APPS,
]

MIDDLEWARE = [
    "apps.common.middleware.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": database_config()}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "web:login"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "guardian.backends.ObjectPermissionBackend",
]
ANONYMOUS_USER_NAME = None  # guardian: no anonymous user row
QUOTE_VALIDITY_DAYS = env_int("QUOTE_VALIDITY_DAYS", 30)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Hashed file names (app.3f2a9c.css): browsers cache static files for days, so a changed
# file needs a new address or people see new pages with old styles.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
}
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env_str("MEDIA_ROOT", str(BASE_DIR / "media")))

REDIS_URL = env_str("REDIS_URL", "redis://localhost:6379/0")
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
# Sessions are read from Redis first and written through to the database, so a page view
# no longer costs a session query.
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
# The leadership dashboard scans a year of premium and claims; show a result up to this old.
EXECUTIVE_SUMMARY_TTL = env_int("EXECUTIVE_SUMMARY_TTL", 60)

CELERY_BROKER_URL = env_str("CELERY_BROKER_URL", "redis://localhost:6379/1")
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 120
CELERY_TIMEZONE = TIME_ZONE
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_HIJACK_ROOT_LOGGER = False  # keep the JSON formatter in workers
CELERY_BEAT_SCHEDULE: dict = {
    "reconcile-payments": {"task": "apps.payments.tasks.reconcile_payments", "schedule": 15 * 60},
    "outbox-relay": {"task": "apps.events.tasks.relay_outbox", "schedule": 10.0},
    "claim-sla-breaches": {"task": "apps.claims.tasks.flag_sla_breaches", "schedule": 15 * 60},
    "renewal-reminders": {
        "task": "apps.renewals.tasks.send_renewal_reminders",
        "schedule": crontab(hour=9, minute=0),
    },
    "policy-expiries": {
        "task": "apps.renewals.tasks.process_expiries",
        "schedule": crontab(hour=0, minute=15),
    },
    "commission-statements": {
        "task": "apps.commissions.tasks.generate_monthly_statements",
        "schedule": crontab(day_of_month=1, hour=2, minute=0),
    },
}

KAFKA_BOOTSTRAP_SERVERS = env_list("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
EVENT_PUBLISHER = env_str("EVENT_PUBLISHER", "memory")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.DefaultPagination",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env_str("THROTTLE_ANON", "60/min"),
        "user": env_str("THROTTLE_USER", "600/min"),
        "login": env_str("THROTTLE_LOGIN", "10/min"),
    },
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
    "NUM_PROXIES": env_int("NUM_PROXIES", 1),
    "COERCE_DECIMAL_TO_STRING": True,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env_int("JWT_ACCESS_MINUTES", 30)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("JWT_REFRESH_DAYS", 7)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Insurance Policy & Claims Management API",
    "DESCRIPTION": "Motor and health insurance: quotes, policies, claims, payments, reports.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "ClaimStatusEnum": "apps.claims.models.ClaimStatus",
        "EndorsementStatusEnum": "apps.endorsements.models.EndorsementStatus",
        "FraudFlagStatusEnum": "apps.fraud.models.FlagStatus",
        "NotificationStatusEnum": "apps.notifications.models.NotificationStatus",
        "PaymentStatusEnum": "apps.payments.models.PaymentStatus",
        "RefundStatusEnum": "apps.payments.models.RefundStatus",
        "PolicyStatusEnum": "apps.policies.models.PolicyStatus",
        "ProposalStatusEnum": "apps.policies.models.ProposalStatus",
        "QuoteStatusEnum": "apps.quotes.models.QuoteStatus",
        "StatementStatusEnum": "apps.commissions.models.StatementStatus",
    },
}

EMAIL_HOST = env_str("EMAIL_HOST")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", "no-reply@example.test")

LOG_FORMAT = env_str("LOG_FORMAT", "json")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "apps.common.logging.RequestIDFilter"}},
    "formatters": {
        "json": {"()": "apps.common.logging.JSONFormatter"},
        "plain": {"format": "%(asctime)s %(levelname)s [%(request_id)s] %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "filters": ["request_id"], "formatter": LOG_FORMAT}
    },
    "root": {"handlers": ["console"], "level": env_str("LOG_LEVEL", "INFO")},
}

SENTRY_DSN = env_str("SENTRY_DSN")

RAZORPAY_KEY_ID = env_str("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = env_str("RAZORPAY_KEY_SECRET")
RAZORPAY_WEBHOOK_SECRET = env_str("RAZORPAY_WEBHOOK_SECRET")
# The mock gateway takes no real money, so it must be opted into outside dev and test.
PAYMENTS_ALLOW_MOCK = env_bool("PAYMENTS_ALLOW_MOCK", False)
PAYMENTS_ALLOW_SIMULATION = False
COMMISSION_TDS_PERCENT = env_str("COMMISSION_TDS_PERCENT", "5")

FRAUD_EARLY_CLAIM_DAYS = env_int("FRAUD_EARLY_CLAIM_DAYS", 30)
FRAUD_REPEAT_PROVIDER_CLAIMS = env_int("FRAUD_REPEAT_PROVIDER_CLAIMS", 3)
FRAUD_FREQUENT_CLAIMS_PER_YEAR = env_int("FRAUD_FREQUENT_CLAIMS_PER_YEAR", 3)

# Hours a claim may sit in each state before it breaches SLA.
CLAIM_SLA_HOURS = {
    "FNOL": 24,
    "DOCUMENTS_PENDING": 168,
    "SURVEY": 72,
    "ASSESSMENT": 48,
    "APPROVED": 72,
}
CLAIM_OFFICER_AUTHORITY_LIMIT = env_int("CLAIM_OFFICER_AUTHORITY_LIMIT", 500000)
CLAIM_DOCUMENT_MAX_BYTES = env_int("CLAIM_DOCUMENT_MAX_BYTES", 5 * 1024 * 1024)
