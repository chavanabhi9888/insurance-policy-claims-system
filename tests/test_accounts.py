import pytest

from apps.accounts.models import KYCStatus, Role, User
from tests.factories import PASSWORD, UserFactory

pytestmark = pytest.mark.django_db
KYC = {
    "pan": "abcde1234f",
    "aadhaar_last4": "4321",
    "date_of_birth": "1992-04-01",
    "address": "12 Sample Road",
    "city": "Pune",
    "pincode": "411001",
}


def test_register_login_refresh_logout(api):
    client = api()
    created = client.post(
        "/api/v1/auth/register",
        {"email": "New@Example.test", "password": PASSWORD, "full_name": "New Person"},
        format="json",
    )
    assert created.status_code == 201
    assert created.data["role"] == Role.CUSTOMER
    assert created.data["email"] == "new@example.test"

    tokens = client.post(
        "/api/v1/auth/login", {"email": "new@example.test", "password": PASSWORD}, format="json"
    ).data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert client.get("/api/v1/auth/me").data["email"] == "new@example.test"

    rotated = client.post("/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json").data
    assert (
        client.post("/api/v1/auth/logout", {"refresh": rotated["refresh"]}, format="json").status_code == 204
    )
    reuse = client.post("/api/v1/auth/refresh", {"refresh": rotated["refresh"]}, format="json")
    assert reuse.status_code == 401


def test_cannot_self_register_as_admin(api):
    api().post(
        "/api/v1/auth/register",
        {"email": "x@example.test", "password": PASSWORD, "full_name": "X", "role": "ADMIN"},
        format="json",
    )
    assert User.objects.get(email="x@example.test").role == Role.CUSTOMER


def test_duplicate_email_and_weak_password_use_error_envelope(api, customer):
    duplicate = api().post(
        "/api/v1/auth/register",
        {"email": customer.email.upper(), "password": PASSWORD, "full_name": "Dup"},
        format="json",
    )
    assert duplicate.status_code == 409
    assert duplicate.data["error"]["code"] == "email_taken"
    assert duplicate.data["error"]["request_id"] != "-"

    weak = api().post(
        "/api/v1/auth/register",
        {"email": "weak@example.test", "password": "123", "full_name": "Weak"},
        format="json",
    )
    assert weak.status_code == 400
    assert weak.data["error"]["code"] == "validation_error"


def test_unauthenticated_is_401(api):
    response = api().get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.data["error"]["code"] == "not_authenticated"


def test_kyc_submit_and_review(api, underwriter):
    user = UserFactory()
    response = api(user).post("/api/v1/auth/me/kyc", KYC, format="json")
    assert response.status_code == 200
    assert response.data["pan_masked"] == "XXXXXX234F"
    assert "pan" not in response.data

    url = f"/api/v1/users/{user.pk}/verify-kyc"
    assert api(user).post(url, {"approve": True}, format="json").status_code == 403
    assert (
        api(underwriter).post(url, {"approve": True}, format="json").data["kyc_status"] == KYCStatus.VERIFIED
    )
    assert api(underwriter).post(url, {"approve": True}, format="json").status_code == 400
    assert api(user).post("/api/v1/auth/me/kyc", KYC, format="json").status_code == 409
    assert user.history.count() >= 3


def test_pan_cannot_be_shared(api):
    api(UserFactory()).post("/api/v1/auth/me/kyc", KYC, format="json")
    response = api(UserFactory()).post("/api/v1/auth/me/kyc", KYC, format="json")
    assert response.data["error"]["code"] == "pan_taken"


def test_only_admin_creates_staff(api, admin_user, underwriter, customer):
    payload = {"email": "s@example.test", "password": PASSWORD, "full_name": "S", "role": "SURVEYOR"}
    assert api(customer).post("/api/v1/users", payload, format="json").status_code == 403
    assert api(underwriter).post("/api/v1/users", payload, format="json").status_code == 403
    assert api(admin_user).post("/api/v1/users", payload, format="json").status_code == 201
    assert api(underwriter).get("/api/v1/users?role=SURVEYOR").data["count"] == 1
