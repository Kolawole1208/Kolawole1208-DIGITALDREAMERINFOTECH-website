from rest_framework.permissions import BasePermission

from apps.accounts.permissions import is_platform_administrator

from .models import CourseAssignment, Enrolment


def has_course_assignment(user, course, permission=None):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    assignments = CourseAssignment.objects.filter(course=course, user=user)
    if permission:
        assignments = assignments.filter(**{permission: True})
    return assignments.exists()


def has_course_enrolment(user, course, statuses=None):
    if not user or not user.is_authenticated or user.role != "student":
        return False
    queryset = Enrolment.objects.filter(student=user, course=course)
    if statuses:
        queryset = queryset.filter(status__in=statuses)
    return queryset.exists()


class IsTrainingUser(BasePermission):
    message = "Your account cannot access training resources."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and (
                is_platform_administrator(user)
                or user.role in {"student", "instructor", "staff"}
            )
        )
