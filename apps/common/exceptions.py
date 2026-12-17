"""Domain errors and the single API error envelope:

{"error": {"code": str, "message": str, "details": obj | null, "request_id": str}}
"""

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .context import get_request_id

logger = logging.getLogger(__name__)


class DomainError(Exception):
    """Raised by services when a business rule is violated."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "business_rule_violation"

    def __init__(self, message: str, *, code: str | None = None, details=None):
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.details = details


class ConflictError(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


class ForbiddenError(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "forbidden"


def _envelope(code, message, details, status_code, headers=None):
    body = {"error": {"code": code, "message": message, "details": details, "request_id": get_request_id()}}
    return Response(body, status=status_code, headers=headers)


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return _envelope(exc.code, exc.message, exc.details, exc.status_code)
    if isinstance(exc, DjangoValidationError):
        details = getattr(exc, "message_dict", None) or exc.messages
        return _envelope("validation_error", "Invalid input.", details, 400)
    if isinstance(exc, IntegrityError):
        logger.warning("integrity error", exc_info=exc)
        return _envelope("conflict", "The request conflicts with existing data.", None, 409)
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = exception_handler(exc, context)
    if response is None:
        return None  # unhandled: Django logs it, returns 500 and Sentry captures it

    headers = {k: v for k, v in response.items() if k.lower() in {"retry-after", "www-authenticate"}}
    if isinstance(exc, exceptions.ValidationError):
        return _envelope("validation_error", "Invalid input.", response.data, response.status_code, headers)
    detail = response.data.get("detail") if isinstance(response.data, dict) else None
    code = getattr(detail, "code", None) or getattr(exc, "default_code", "error")
    return _envelope(code, str(detail or "Request failed."), None, response.status_code, headers)
