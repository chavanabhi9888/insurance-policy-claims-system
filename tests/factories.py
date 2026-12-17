import factory
from factory.django import DjangoModelFactory

from apps.accounts.models import KYCStatus, Role, User

PASSWORD = "Str0ng-Passw0rd!"


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@example.test")
    full_name = factory.Sequence(lambda n: f"Test User {n}")
    phone = "9000000000"
    role = Role.CUSTOMER
    password = factory.django.Password(PASSWORD)


class CustomerFactory(UserFactory):
    kyc_status = KYCStatus.VERIFIED
    city = "Pune"
