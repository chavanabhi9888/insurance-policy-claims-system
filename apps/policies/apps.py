from django.apps import AppConfig


class PoliciesConfig(AppConfig):
    name = "apps.policies"

    def ready(self):
        from apps.payments import handlers
        from apps.payments.models import PaymentPurpose

        from .services import fulfil_proposal_payment

        handlers.register(PaymentPurpose.PROPOSAL, fulfil_proposal_payment)
