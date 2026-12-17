"""Object-level access.

Customers, agents and surveyors only see objects they hold a guardian ``view_*`` permission on.
Back-office roles see everything of the kinds their job needs.
"""

from django.db.models import Model, QuerySet
from guardian.shortcuts import assign_perm, get_objects_for_user, remove_perm


def grant_view(obj: Model, *users) -> None:
    codename = f"view_{obj._meta.model_name}"
    for user in {u for u in users if u is not None}:
        assign_perm(f"{obj._meta.app_label}.{codename}", user, obj)


def revoke_view(obj: Model, user) -> None:
    remove_perm(f"{obj._meta.app_label}.view_{obj._meta.model_name}", user, obj)


def visible_to(queryset: QuerySet, user, *, staff_roles: tuple[str, ...]) -> QuerySet:
    if not user.is_authenticated:  # schema generation
        return queryset.none()
    if user.role in staff_roles or user.is_superuser:
        return queryset
    opts = queryset.model._meta
    return get_objects_for_user(
        user, f"{opts.app_label}.view_{opts.model_name}", klass=queryset, accept_global_perms=False
    )
