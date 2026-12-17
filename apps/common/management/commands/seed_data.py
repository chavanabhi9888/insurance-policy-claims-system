"""Fictional Indian sample data, created through the real services."""

import uuid
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import KYCStatus, Role, User
from apps.claims import services as claims
from apps.claims.rules import REQUIRED_DOCUMENTS
from apps.commissions.catalogue import load_commission_rules
from apps.payments import services as payments
from apps.policies import services as policies
from apps.policies.models import Policy
from apps.products.catalogue import load_catalogue
from apps.quotes import services as quotes

DOMAIN = "example.test"
STAFF = [
    ("admin", "Meera Krishnan", Role.ADMIN),
    ("underwriter", "Sanjay Kulkarni", Role.UNDERWRITER),
    ("officer", "Farah Siddiqui", Role.CLAIMS_OFFICER),
    ("surveyor", "Joseph Mathew", Role.SURVEYOR),
    ("agent", "Harpreet Singh", Role.AGENT),
]
CUSTOMERS = [
    ("aarav", "Aarav Sharma", "Pune", "MH12"),
    ("diya", "Diya Iyer", "Chennai", "TN09"),
    ("kabir", "Kabir Banerjee", "Kolkata", "WB02"),
    ("ananya", "Ananya Reddy", "Hyderabad", "TS07"),
    ("rohan", "Rohan Deshmukh", "Nagpur", "MH31"),
    ("isha", "Isha Gupta", "Jaipur", "RJ14"),
    ("vivaan", "Vivaan Nair", "Bengaluru", "KA05"),
    ("saanvi", "Saanvi Patel", "Ahmedabad", "GJ01"),
]


class Command(BaseCommand):
    help = "Load catalogue, demo users, policies and claims (non-production only)."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Demo-Passw0rd!2026", help="password for demo users")

    @transaction.atomic
    def handle(self, *args, password, **options):
        if not settings.PAYMENTS_ALLOW_MOCK:
            raise CommandError("seed_data is disabled where the mock gateway is not allowed (production).")
        motor, health = load_catalogue()
        load_commission_rules()
        if User.objects.filter(email=f"admin@{DOMAIN}").exists():
            self.stdout.write("Demo data already present; catalogue refreshed.")
            return

        staff = {}
        for handle, name, role in STAFF:
            staff[role] = User.objects.create_user(
                f"{handle}@{DOMAIN}",
                password,
                full_name=name,
                role=role,
                phone="9000000000",
                is_staff=role == Role.ADMIN,
                is_superuser=role == Role.ADMIN,
            )
        agent, officer, surveyor = staff[Role.AGENT], staff[Role.CLAIMS_OFFICER], staff[Role.SURVEYOR]

        issued = []
        today = timezone.localdate()
        for index, (handle, name, city, rto) in enumerate(CUSTOMERS):
            customer = User.objects.create_user(
                f"{handle}@{DOMAIN}",
                password,
                full_name=name,
                city=city,
                phone=f"90000001{index:02d}",
                kyc_status=KYCStatus.VERIFIED,
                pan=f"ABCPD{1000 + index}{'ABCDEFGH'[index]}",
                date_of_birth=today.replace(year=1988, day=1),
            )
            seller = agent if index % 2 == 0 else None
            if index < 5:
                product = motor
                inputs = {
                    "registration_number": f"{rto}AB{2000 + index}",
                    "make_model": ["Compact Hatch", "City Sedan", "Urban SUV"][index % 3],
                    "ex_showroom_price": str(600000 + index * 150000),
                    "engine_cc": [998, 1197, 1497][index % 3],
                    "registration_date": str(today - timedelta(days=800 + index * 200)),
                    "city": city,
                    "ncb_years": index % 2,
                    "addons": ["ZERO_DEP", "RSA"] if index % 2 == 0 else ["RSA"],
                }
            else:
                product = health
                inputs = {
                    "members": [
                        {"name": name, "relation": "self", "date_of_birth": "1988-03-14"},
                        {"name": "Family Member", "relation": "spouse", "date_of_birth": "1990-07-02"},
                    ],
                    "sum_insured": "500000",
                    "city": city,
                    "addons": ["HOSPITAL_CASH"],
                }
            quote = quotes.create_quote(product=product, customer=customer, agent=seller, inputs=inputs)
            proposal = policies.create_proposal(
                quote=quote, start_date=today, nominee_name="Family Member", nominee_relation="spouse"
            )
            payment = policies.start_payment(proposal=proposal)
            payments.apply_capture(
                order_id=payment.gateway_order_id,
                gateway_payment_id=f"pay_seed_{uuid.uuid4().hex[:12]}",
                amount=payment.amount,
            )
            issued.append(Policy.objects.get(proposal=proposal))

        # Back-date so reports, renewals and claims have something to show.
        for index, policy in enumerate(issued):
            end = today + timedelta(days=[6, 14, 28, 120, 200, 250, 300, 340][index])
            Policy.objects.filter(pk=policy.pk).update(start_date=end - timedelta(days=364), end_date=end)
            policy.versions.update(effective_from=end - timedelta(days=364))
            policy.refresh_from_db()

        self._claim(issued[0], officer, surveyor, stage="settled")
        self._claim(issued[1], officer, surveyor, stage="assessment")
        self._claim(issued[2], officer, surveyor, stage="registered")
        self._claim(issued[5], officer, surveyor, stage="assessment")

        self.stdout.write(self.style.SUCCESS(f"Seeded {len(issued)} policies and 4 claims."))
        self.stdout.write(f"Log in as admin@{DOMAIN}, officer@{DOMAIN}, aarav@{DOMAIN}, ... / {password}")

    def _claim(self, policy, officer, surveyor, *, stage):
        from django.core.files.base import ContentFile

        claim = claims.register_claim(
            policy=policy,
            actor=policy.customer,
            incident_date=timezone.localdate() - timedelta(days=3),
            description="Sample incident for demonstration",
            provider_name="Sample Care Centre",
            claimed_amount="40000",
        )
        if stage == "registered":
            return
        claims.request_documents(claim=claim, actor=officer)
        for doc_type in REQUIRED_DOCUMENTS[policy.product.line]:
            upload = ContentFile(b"%PDF-1.4 sample", name=f"{doc_type.lower()}.pdf")
            document = claims.add_document(
                claim=claim, actor=policy.customer, doc_type=doc_type, upload=upload
            )
            claims.verify_document(document=document, actor=officer)
        claims.assign_surveyor(claim=claim, actor=officer, surveyor=surveyor)
        claims.submit_survey(claim=claim, actor=surveyor, findings="Damage verified", estimated_loss="35000")
        if stage != "settled":
            return
        claims.approve_claim(claim=claim, actor=officer)
        claims.settle_claim(claim=claim, actor=officer, payout_reference=f"NEFT-{claim.number}")
