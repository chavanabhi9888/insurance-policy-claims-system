"""Project-specific items for ``manage.py check --deploy``."""

from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security, deploy=True)
def payment_and_demo_settings(app_configs, **kwargs):
    problems = []
    if settings.PAYMENTS_ALLOW_MOCK or settings.PAYMENTS_ALLOW_SIMULATION:
        problems.append(Warning("Mock payments or payment simulation are enabled.", id="insurance.W001"))
    if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
        problems.append(Warning("Razorpay API keys are not configured.", id="insurance.W002"))
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        problems.append(
            Warning("RAZORPAY_WEBHOOK_SECRET is empty; every webhook will be rejected.", id="insurance.W003")
        )
    return problems
