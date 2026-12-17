import shutil
from datetime import timedelta

import pytest
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.commissions.catalogue import load_commission_rules
from apps.products.catalogue import load_catalogue
from tests.factories import CustomerFactory, UserFactory


@pytest.fixture(autouse=True)
def _clean_state():
    cache.clear()
    yield


@pytest.fixture(scope="session", autouse=True)
def _clean_media():
    yield
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


@pytest.fixture
def catalogue(db):
    motor, health = load_catalogue()
    load_commission_rules()
    return {"motor": motor, "health": health}


@pytest.fixture
def customer(db):
    return CustomerFactory()


@pytest.fixture
def other_customer(db):
    return CustomerFactory()


@pytest.fixture
def agent(db):
    return UserFactory(role=Role.AGENT)


@pytest.fixture
def surveyor(db):
    return UserFactory(role=Role.SURVEYOR)


@pytest.fixture
def officer(db):
    return UserFactory(role=Role.CLAIMS_OFFICER)


@pytest.fixture
def underwriter(db):
    return UserFactory(role=Role.UNDERWRITER)


@pytest.fixture
def admin_user(db):
    return UserFactory(role=Role.ADMIN, is_staff=True)


@pytest.fixture
def api():
    def client_for(user=None):
        client = APIClient()
        if user:
            client.force_authenticate(user)
        return client

    return client_for


def years_ago(years: float):
    return timezone.localdate() - timedelta(days=int(365.25 * years) + 2)


@pytest.fixture
def motor_inputs():
    return {
        "registration_number": "MH12AB1234",
        "make_model": "Sample Hatchback",
        "ex_showroom_price": "800000.00",
        "engine_cc": 1197,
        "registration_date": years_ago(2).isoformat(),
        "city": "Pune",
        "ncb_years": 1,
        "addons": ["ZERO_DEP", "RSA"],
    }


@pytest.fixture
def health_inputs():
    return {
        "members": [
            {"name": "Asha", "relation": "self", "date_of_birth": years_ago(34).isoformat()},
            {"name": "Ravi", "relation": "spouse", "date_of_birth": years_ago(36).isoformat()},
        ],
        "sum_insured": "500000",
        "city": "Mumbai",
        "addons": [],
    }
