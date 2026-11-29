from rest_framework.permissions import BasePermission

from .models import User


def is_platform_administrator(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or (user.is_staff and user.role == User.Role.ADMINISTRATOR)
        )
    )


def is_staff_portal_user(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (
            is_platform_administrator(user)
            or user.role == User.Role.STAFF
        )
    )


def has_staff_permission(user, permission):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if is_platform_administrator(user):
        return True
    if user.role != User.Role.STAFF or not permission:
        return False
    if isinstance(permission, (tuple, list, set)):
        return all(user.has_perm(code) for code in permission)
    return user.has_perm(permission)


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


class IsStaffPortalUser(BasePermission):
    message = "Only active staff or platform administrators can access this portal."

    def has_permission(self, request, view):
        return is_staff_portal_user(request.user)


class HasStaffPermission(BasePermission):
    message = "Your account has not been granted permission for this operation."

    def has_permission(self, request, view):
        return has_staff_permission(
            request.user,
            getattr(view, "required_permission", None),
        )
