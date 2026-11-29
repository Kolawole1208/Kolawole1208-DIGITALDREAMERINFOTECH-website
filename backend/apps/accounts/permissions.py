from rest_framework.permissions import BasePermission

from .models import User


def is_platform_administrator(user):
    return bool(
        user
        and user.is_authenticated
        and (
            user.is_superuser
            or (user.is_staff and user.role == User.Role.ADMINISTRATOR)
        )
    )


class HasRequiredRole(BasePermission):
    message = "Your account role does not have permission to perform this action."

    def has_permission(self, request, view):
        user = request.user
        required_roles = getattr(view, "required_roles", ())
        return (
            user is not None
            and user.is_authenticated
            and user.role in required_roles
        )


class IsPlatformAdministrator(BasePermission):
    message = "Only an authorised platform administrator can perform this action."

    def has_permission(self, request, view):
        return is_platform_administrator(request.user)
