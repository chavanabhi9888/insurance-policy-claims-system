from django.apps import AppConfig


class EndorsementsConfig(AppConfig):
    name = "apps.endorsements"

    def ready(self):
        from apps.payments import handlers
        from apps.payments.models import PaymentPurpose

        from .services import fulfil_endorsement_payment

        handlers.register(PaymentPurpose.ENDORSEMENT, fulfil_endorsement_payment)
