from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from apps.common.exceptions import DomainError


def error_text(exc) -> str:
    if isinstance(exc, ValidationError):
        return " ".join(exc.messages)
    missing = (exc.details or {}).get("missing") if isinstance(exc.details, dict) else None
    if missing:
        return f"{exc.message} Missing: {', '.join(m.replace('_', ' ').lower() for m in missing)}."
    return exc.message


def back(request):
    target = request.headers.get("Referer", "")
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return redirect(target)
    return redirect("web:home")


def page(*roles):
    """Logged in, optionally role limited, with business errors shown as friendly messages."""

    def decorate(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if roles and not (user.is_superuser or user.role in roles):
                raise PermissionDenied
            try:
                return view(request, *args, **kwargs)
            except (DomainError, ValidationError) as exc:
                messages.error(request, error_text(exc))
                return back(request)

        return login_required(wrapper)

    return decorate
