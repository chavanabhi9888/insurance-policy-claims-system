from .base import *  # noqa: F403
from .env import env_bool, env_str

DEBUG = env_bool("DJANGO_DEBUG", True)
PAYMENTS_ALLOW_SIMULATION = env_bool("PAYMENTS_ALLOW_SIMULATION", True)
PAYMENTS_ALLOW_MOCK = True
RAZORPAY_WEBHOOK_SECRET = env_str("RAZORPAY_WEBHOOK_SECRET", "local-webhook-secret")
