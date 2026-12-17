"""Payment gateway port with a Razorpay adapter and an in-process mock."""

import hashlib
import hmac
import uuid
from decimal import Decimal
from typing import ClassVar, Protocol

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.common.exceptions import DomainError
from apps.common.money import to_money


class GatewayError(DomainError):
    status_code = 502
    default_code = "gateway_error"


class PaymentGateway(Protocol):
    name: str

    def create_order(self, amount: Decimal, currency: str, receipt: str) -> str: ...

    def fetch_captured_payment(self, order_id: str) -> tuple[str, Decimal] | None: ...

    def refund(self, payment_id: str, amount: Decimal, idempotency_key: str) -> str: ...


def to_paise(amount: Decimal) -> int:
    return int(to_money(amount) * 100)


def from_paise(paise: int) -> Decimal:
    return to_money(Decimal(paise) / 100)


class RazorpayGateway:
    name = "razorpay"
    base_url = "https://api.razorpay.com/v1"

    def __init__(self, key_id: str, key_secret: str):
        self.auth = (key_id, key_secret)

    def _call(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = requests.request(
                method, f"{self.base_url}{path}", auth=self.auth, timeout=10, **kwargs
            )
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            raise GatewayError("The payment gateway is unavailable.") from exc

    def create_order(self, amount, currency, receipt):
        body = {"amount": to_paise(amount), "currency": currency, "receipt": receipt, "payment_capture": 1}
        return self._call("POST", "/orders", json=body)["id"]

    def fetch_captured_payment(self, order_id):
        for item in self._call("GET", f"/orders/{order_id}/payments").get("items", []):
            if item.get("status") == "captured":
                return item["id"], from_paise(item["amount"])
        return None

    def refund(self, payment_id, amount, idempotency_key):
        return self._call(
            "POST",
            f"/payments/{payment_id}/refund",
            json={"amount": to_paise(amount), "receipt": idempotency_key},
            headers={"X-Refund-Idempotency": idempotency_key},
        )["id"]


class MockGateway:
    """Deterministic stand-in. ``captured`` lets tests and reconciliation simulate the gateway."""

    name = "mock"
    captured: ClassVar[dict[str, tuple[str, Decimal]]] = {}

    def create_order(self, amount, currency, receipt):
        return f"order_mock_{uuid.uuid4().hex[:16]}"

    def fetch_captured_payment(self, order_id):
        return self.captured.get(order_id)

    def refund(self, payment_id, amount, idempotency_key):
        return f"rfnd_mock_{hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]}"


def get_gateway() -> PaymentGateway:
    if settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET:
        return RazorpayGateway(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    if settings.PAYMENTS_ALLOW_MOCK:
        return MockGateway()
    raise ImproperlyConfigured("Razorpay keys are missing and the mock gateway is not allowed.")


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    """Fail closed when no secret is configured."""
    if not secret or not signature:
        return False
    return hmac.compare_digest(sign(body, secret).encode(), signature.encode())
