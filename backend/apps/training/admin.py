from django.contrib import admin, messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import ValidationError as APIValidationError

from apps.accounts.permissions import is_platform_administrator

from .models import (
    AttendanceRecord,
    Course,
    CourseAssignment,
    CourseModule,
    Enrolment,
    Lesson,
    LessonProgress,
    TrainingProgramme,
    TrainingSchedule,
)
from .services import change_enrolment_status


class PlatformAdminOnly:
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


class CourseAssignmentInline(admin.TabularInline):
    model = CourseAssignment
    extra = 0
    autocomplete_fields = ("user",)


class CourseModuleInline(admin.TabularInline):
    model = CourseModule
    extra = 0
    can_delete = False


class LessonInline(admin.TabularInline):
    model = Lesson
    extra = 0
    can_delete = False


class TrainingScheduleInline(admin.TabularInline):
    model = TrainingSchedule
    extra = 0
    can_delete = False


@admin.register(TrainingProgramme)
class TrainingProgrammeAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = (
        "title",
        "category",
        "delivery_method",
        "is_active",
        "is_published",
        "archived_at",
    )
    list_filter = ("category", "delivery_method", "is_active", "is_published")
    search_fields = ("title", "slug", "description")
    readonly_fields = ("created_at", "updated_at", "archived_at")
    actions = ("archive_selected",)

    @admin.action(description="Archive selected programmes")
    def archive_selected(self, request, queryset):
        count = 0
        for programme in queryset.filter(archived_at__isnull=True):
            programme.archived_at = timezone.now()
            programme.save(
                update_fields=("archived_at", "is_active", "is_published", "updated_at")
            )
            count += 1
        self.message_user(request, f"Archived {count} programme(s).")


@admin.register(Course)
class CourseAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("title", "programme", "level", "duration_hours", "is_published")
    list_filter = ("programme", "level", "is_published")
    search_fields = ("title", "slug", "programme__title")
    autocomplete_fields = ("programme",)
    readonly_fields = ("created_at", "updated_at")
    inlines = (CourseAssignmentInline, CourseModuleInline, TrainingScheduleInline)


@admin.register(CourseAssignment)
class CourseAssignmentAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("course", "user", "can_manage_attendance", "can_manage_progress")
    list_filter = ("can_manage_attendance", "can_manage_progress")
    search_fields = ("course__title", "user__username", "user__email")
    autocomplete_fields = ("course", "user")
    readonly_fields = ("created_at",)


@admin.register(CourseModule)
class CourseModuleAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("title", "course", "position", "updated_at")
    list_filter = ("course__programme", "course")
    search_fields = ("title", "course__title")
    autocomplete_fields = ("course",)
    readonly_fields = ("created_at", "updated_at")
    inlines = (LessonInline,)


@admin.register(Lesson)
class LessonAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("title", "module", "position", "updated_at")
    list_filter = ("module__course__programme", "module__course")
    search_fields = ("title", "module__title", "module__course__title")
    autocomplete_fields = ("module",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Enrolment)
class EnrolmentAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("student", "course", "status", "requested_at", "reviewed_at")
    list_filter = ("status", "course__programme", "requested_at")
    search_fields = ("student__username", "student__email", "course__title")
    autocomplete_fields = ("student", "course", "reviewed_by")
    readonly_fields = ("status", "reviewed_by", "requested_at", "reviewed_at", "updated_at")
    actions = (
        "approve_selected",
        "reject_selected",
        "activate_selected",
        "complete_selected",
    )

    def _apply_status(self, request, queryset, status_value, label):
        succeeded = 0
        failures = []
        for enrolment in queryset:
            try:
                change_enrolment_status(
                    enrolment.pk,
                    request.user,
                    status_value,
                    enrolment.decision_note,
                )
                succeeded += 1
            except (APIValidationError, DjangoValidationError) as error:
                failures.append(f"{enrolment.pk}: {error}")
        if succeeded:
            self.message_user(request, f"{label} {succeeded} enrolment(s).")
        if failures:
            self.message_user(
                request,
                "Some enrolments were not changed: " + "; ".join(failures),
                level=messages.ERROR,
            )

    @admin.action(description="Approve selected enrolments")
    def approve_selected(self, request, queryset):
        self._apply_status(request, queryset, Enrolment.Status.APPROVED, "Approved")

    @admin.action(description="Reject selected enrolments")
    def reject_selected(self, request, queryset):
        self._apply_status(request, queryset, Enrolment.Status.REJECTED, "Rejected")

    @admin.action(description="Activate selected enrolments")
    def activate_selected(self, request, queryset):
        self._apply_status(request, queryset, Enrolment.Status.ACTIVE, "Activated")

    @admin.action(description="Complete selected enrolments")
    def complete_selected(self, request, queryset):
        self._apply_status(request, queryset, Enrolment.Status.COMPLETED, "Completed")


@admin.register(TrainingSchedule)
class TrainingScheduleAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("course", "date", "start_time", "end_time", "instructor", "status")
    list_filter = ("status", "course__programme", "date")
    search_fields = ("course__title", "location", "instructor__username")
    autocomplete_fields = ("course", "instructor")
    readonly_fields = ("created_at", "updated_at")


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("schedule", "enrolment", "status", "recorded_by", "updated_at")
    list_filter = ("status", "schedule__date", "schedule__course")
    search_fields = ("enrolment__student__username", "schedule__course__title")
    autocomplete_fields = ("schedule", "enrolment", "recorded_by")
    readonly_fields = ("created_at", "updated_at")


@admin.register(LessonProgress)
class LessonProgressAdmin(PlatformAdminOnly, admin.ModelAdmin):
    list_display = ("enrolment", "lesson", "status", "updated_by", "updated_at")
    list_filter = ("status", "lesson__module__course")
    search_fields = ("enrolment__student__username", "lesson__title", "lesson__module__course__title")
    autocomplete_fields = ("enrolment", "lesson", "updated_by")
    readonly_fields = ("created_at", "updated_at")
