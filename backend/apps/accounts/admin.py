from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction

from rest_framework.exceptions import ValidationError as APIValidationError

from .models import (
    CustomerProfile,
    QuotationRequest,
    SIWESApplication,
    SIWESPlacement,
    SIWESProgressUpdate,
    StudentProfile,
    User,
)
from .permissions import is_platform_administrator
from .services import transition_siwes_application


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Personal information", {"fields": ("first_name", "last_name", "email")}),
        ("Platform account", {"fields": ("role", "is_active")}),
        ("Operational access", {"fields": ("groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "email",
                    "first_name",
                    "last_name",
                    "role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )
    list_display = ("username", "email", "first_name", "last_name", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("username", "email", "first_name", "last_name")

    def has_module_permission(self, request):
        return is_platform_administrator(request.user)

    def has_view_permission(self, request, obj=None):
        if not is_platform_administrator(request.user):
            return False
        return obj is None or request.user.is_superuser or not obj.is_superuser

    def has_add_permission(self, request):
        return is_platform_administrator(request.user)

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if not request.user.is_superuser:
            return queryset.filter(is_superuser=False)
        return queryset

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            if not change:
                obj.is_superuser = False
            obj.is_staff = obj.role == User.Role.ADMINISTRATOR
        super().save_model(request, obj, form, change)


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "phone", "updated_at")
    search_fields = ("user__username", "user__email", "organization")


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "institution", "department", "updated_at")
    search_fields = ("user__username", "user__email", "institution", "department")


@admin.register(QuotationRequest)
class QuotationRequestAdmin(admin.ModelAdmin):
    list_display = ("reference", "full_name", "category", "status", "created_at")
    list_filter = ("category", "status", "created_at")
    search_fields = ("reference", "full_name", "email", "phone", "service")
    readonly_fields = ("reference", "created_at", "updated_at")


@admin.register(SIWESApplication)
class SIWESApplicationAdmin(admin.ModelAdmin):
    list_display = ("reference", "student", "institution", "status", "submitted_at")
    list_filter = ("status", "institution", "submitted_at")
    search_fields = ("reference", "student__username", "student__email", "institution")
    readonly_fields = (
        "reference",
        "student",
        "status",
        "reviewed_by",
        "reviewed_at",
        "submitted_at",
        "updated_at",
    )
    actions = (
        "mark_under_review",
        "request_information",
        "approve_selected",
        "decline_selected",
        "start_selected",
        "complete_selected",
    )

    def has_module_permission(self, request):
        return is_platform_administrator(request.user)

    def has_view_permission(self, request, obj=None):
        return is_platform_administrator(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return is_platform_administrator(request.user)

    def has_delete_permission(self, request, obj=None):
        return False

    def _transition(self, request, queryset, new_status, label):
        succeeded = 0
        failures = []
        for application in queryset:
            try:
                transition_siwes_application(
                    application.pk,
                    request.user,
                    new_status,
                    application.information_requested,
                )
                succeeded += 1
            except (APIValidationError, DjangoValidationError) as error:
                failures.append(f"{application.reference}: {error}")
        if succeeded:
            self.message_user(request, f"{label} {succeeded} application(s).")
        if failures:
            self.message_user(
                request,
                "Some applications were not changed: " + "; ".join(failures),
                level=messages.ERROR,
            )

    @admin.action(description="Mark selected applications under review")
    def mark_under_review(self, request, queryset):
        self._transition(
            request,
            queryset,
            SIWESApplication.Status.UNDER_REVIEW,
            "Marked under review",
        )

    @admin.action(description="Request information from selected students")
    def request_information(self, request, queryset):
        self._transition(
            request,
            queryset,
            SIWESApplication.Status.AWAITING_INFORMATION,
            "Requested information for",
        )

    @admin.action(description="Approve selected applications")
    def approve_selected(self, request, queryset):
        self._transition(
            request,
            queryset,
            SIWESApplication.Status.APPROVED,
            "Approved",
        )

    @admin.action(description="Decline selected applications")
    def decline_selected(self, request, queryset):
        self._transition(
            request,
            queryset,
            SIWESApplication.Status.DECLINED,
            "Declined",
        )

    @admin.action(description="Mark selected placements in progress")
    def start_selected(self, request, queryset):
        self._transition(
            request,
            queryset,
            SIWESApplication.Status.IN_PROGRESS,
            "Started",
        )

    @admin.action(description="Mark selected placements completed")
    def complete_selected(self, request, queryset):
        self._transition(
            request,
            queryset,
            SIWESApplication.Status.COMPLETED,
            "Completed",
        )


@admin.register(SIWESPlacement)
class SIWESPlacementAdmin(admin.ModelAdmin):
    list_display = ("application", "organization", "supervisor", "start_date", "end_date")
    list_filter = ("organization", "start_date", "end_date")
    search_fields = (
        "application__reference",
        "application__student__username",
        "organization",
        "supervisor__username",
        "supervisor__email",
    )
    autocomplete_fields = ("application", "supervisor", "created_by")
    readonly_fields = ("created_by", "created_at", "updated_at")

    def has_module_permission(self, request):
        return is_platform_administrator(request.user)

    def has_view_permission(self, request, obj=None):
        return is_platform_administrator(request.user)

    def has_add_permission(self, request):
        return is_platform_administrator(request.user)

    def has_change_permission(self, request, obj=None):
        return is_platform_administrator(request.user)

    def has_delete_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "supervisor":
            kwargs["queryset"] = User.objects.filter(
                role__in=(User.Role.INSTRUCTOR, User.Role.STAFF),
                is_active=True,
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if change:
            super().save_model(request, obj, form, change)
            return
        obj.created_by = request.user
        super().save_model(request, obj, form, change)
        transition_siwes_application(
            obj.application_id,
            request.user,
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
        )


@admin.register(SIWESProgressUpdate)
class SIWESProgressUpdateAdmin(admin.ModelAdmin):
    list_display = ("placement", "created_by", "visible_to_student", "created_at")
    list_filter = ("visible_to_student", "created_at")
    search_fields = (
        "placement__application__reference",
        "placement__application__student__username",
        "created_by__username",
    )
    autocomplete_fields = ("placement", "created_by")
    readonly_fields = ("created_by", "created_at")

    def has_module_permission(self, request):
        return is_platform_administrator(request.user)

    def has_view_permission(self, request, obj=None):
        return is_platform_administrator(request.user)

    def has_add_permission(self, request):
        return is_platform_administrator(request.user)

    def has_change_permission(self, request, obj=None):
        return is_platform_administrator(request.user)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
