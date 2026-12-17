from rest_framework.permissions import SAFE_METHODS, BasePermission


def has_role(*roles: str):
    """Permission class allowing only the given roles (superusers always pass)."""

    class HasRole(BasePermission):
        message = "Your role is not allowed to perform this action."

        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and (user.is_superuser or user.role in roles))

    return HasRole


def read_only_or_role(*roles: str):
    class ReadOnlyOrRole(has_role(*roles)):
        def has_permission(self, request, view):
            if request.method in SAFE_METHODS:
                return bool(request.user and request.user.is_authenticated)
            return super().has_permission(request, view)

    return ReadOnlyOrRole
