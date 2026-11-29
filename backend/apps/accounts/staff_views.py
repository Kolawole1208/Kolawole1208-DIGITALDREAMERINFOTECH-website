from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.training.models import (
    AttendanceRecord,
    Course,
    Enrolment,
    TrainingSchedule,
)
from apps.training.serializers import (
    CourseListSerializer,
    EnrolmentSerializer,
    EnrolmentStatusSerializer,
    TrainingScheduleSerializer,
)
from apps.training.services import change_enrolment_status

from .models import SIWESApplication, SIWESPlacement, User
from .permissions import (
    HasStaffPermission,
    IsStaffPortalUser,
    has_staff_permission,
)
from .serializers import (
    SIWESApplicationStatusSerializer,
    SIWESPlacementAdminSerializer,
    StaffSIWESApplicationSerializer,
    StaffSIWESPlacementSerializer,
    StaffSIWESPlacementUpdateSerializer,
    StaffStudentSerializer,
    UserSummarySerializer,
)
from .services import transition_siwes_application


PERMISSIONS = {
    "view_students": "accounts.view_user",
    "view_courses": "training.view_course",
    "view_enrolments": "training.view_enrolment",
    "manage_enrolments": "training.change_enrolment",
    "view_siwes": "accounts.view_siwesapplication",
    "review_siwes": "accounts.review_siwes_applications",
    "view_placements": "accounts.view_siwesplacement",
    "add_placements": "accounts.add_siwesplacement",
    "change_placements": "accounts.change_siwesplacement",
    "view_schedules": "training.view_trainingschedule",
    "add_schedules": "training.add_trainingschedule",
    "change_schedules": "training.change_trainingschedule",
    "view_attendance": "training.view_attendancerecord",
}


def _has(user, capability):
    return has_staff_permission(user, PERMISSIONS[capability])


def _validate_choice(value, choices, field):
    if value and value not in {choice for choice, _ in choices}:
        raise ValidationError(
            {field: "Select a valid filter value."}
        )


class StaffDashboardView(APIView):
    permission_classes = [IsStaffPortalUser]

    def get(self, request):
        user = request.user
        access = {capability: _has(user, capability) for capability in PERMISSIONS}
        summary = {}
        if access["view_students"]:
            summary["student_accounts"] = User.objects.filter(
                role=User.Role.STUDENT
            ).count()
            summary["customer_accounts"] = User.objects.filter(
                role=User.Role.CUSTOMER
            ).count()
        if access["view_enrolments"]:
            summary["pending_enrolments"] = Enrolment.objects.filter(
                status=Enrolment.Status.PENDING
            ).count()
        if access["view_siwes"]:
            summary["siwes_applications_requiring_review"] = (
                SIWESApplication.objects.filter(
                    status__in=(
                        SIWESApplication.Status.SUBMITTED,
                        SIWESApplication.Status.UNDER_REVIEW,
                    )
                ).count()
            )
        if access["view_schedules"]:
            summary["upcoming_training_sessions"] = TrainingSchedule.objects.filter(
                date__gte=timezone.localdate(),
                status=TrainingSchedule.Status.SCHEDULED,
            ).count()

        recent_activity = []
        if access["view_enrolments"]:
            for enrolment in (
                Enrolment.objects.filter(reviewed_at__isnull=False)
                .select_related("course")
                .order_by("-reviewed_at")[:5]
            ):
                recent_activity.append(
                    {
                        "kind": "enrolment",
                        "detail": f"{enrolment.course.title}: {enrolment.get_status_display()}",
                        "date": enrolment.reviewed_at,
                    }
                )
        if access["view_siwes"]:
            for application in (
                SIWESApplication.objects.filter(reviewed_at__isnull=False)
                .order_by("-reviewed_at")[:5]
            ):
                recent_activity.append(
                    {
                        "kind": "SIWES",
                        "detail": (
                            f"{application.reference}: "
                            f"{application.get_status_display()}"
                        ),
                        "date": application.reviewed_at,
                    }
                )
        if access["view_attendance"]:
            for record in (
                AttendanceRecord.objects.select_related("schedule__course")
                .order_by("-updated_at")[:5]
            ):
                recent_activity.append(
                    {
                        "kind": "attendance",
                        "detail": (
                            f"{record.schedule.course.title}: "
                            f"{record.get_status_display()}"
                        ),
                        "date": record.updated_at,
                    }
                )
        recent_activity.sort(key=lambda activity: activity["date"], reverse=True)

        return Response(
            {
                "user": UserSummarySerializer(user).data,
                "summary": summary,
                "permissions": access,
                "recent_activity": recent_activity[:8],
            }
        )


class StaffStudentListView(generics.ListAPIView):
    permission_classes = [HasStaffPermission]
    required_permission = PERMISSIONS["view_students"]
    serializer_class = StaffStudentSerializer

    def get_queryset(self):
        queryset = User.objects.filter(role=User.Role.STUDENT).select_related(
            "student_profile"
        )
        search = self.request.query_params.get("search", "").strip()
        course = self.request.query_params.get("course", "").strip()
        enrolment_status = self.request.query_params.get(
            "enrolment_status",
            "",
        ).strip()
        _validate_choice(enrolment_status, Enrolment.Status.choices, "enrolment_status")
        if course or enrolment_status:
            if not _has(self.request.user, "view_enrolments"):
                raise PermissionDenied(
                    "Training filters require permission to view enrolments."
                )
            if course:
                queryset = queryset.filter(
                    training_enrolments__course__slug=course
                )
            if enrolment_status:
                queryset = queryset.filter(
                    training_enrolments__status=enrolment_status
                )
            queryset = queryset.distinct()
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search)
                | Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )
        return queryset


class StaffCourseListView(generics.ListAPIView):
    permission_classes = [HasStaffPermission]
    required_permission = PERMISSIONS["view_courses"]
    serializer_class = CourseListSerializer
    queryset = Course.objects.select_related("programme").prefetch_related(
        "assignments__user"
    )


class StaffSupervisorListView(generics.ListAPIView):
    permission_classes = [HasStaffPermission]
    required_permission = PERMISSIONS["view_students"]
    serializer_class = UserSummarySerializer
    queryset = User.objects.filter(
        role__in=(User.Role.INSTRUCTOR, User.Role.STAFF),
        is_active=True,
    )


class StaffEnrolmentListView(generics.ListAPIView):
    permission_classes = [HasStaffPermission]
    required_permission = PERMISSIONS["view_enrolments"]
    serializer_class = EnrolmentSerializer

    def get_queryset(self):
        queryset = Enrolment.objects.select_related(
            "course__programme",
            "student",
        )
        status_filter = self.request.query_params.get("status", "").strip()
        _validate_choice(status_filter, Enrolment.Status.choices, "status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        course = self.request.query_params.get("course", "").strip()
        programme = self.request.query_params.get("programme", "").strip()
        search = self.request.query_params.get("search", "").strip()
        if course:
            queryset = queryset.filter(course__slug=course)
        if programme:
            queryset = queryset.filter(course__programme__slug=programme)
        if search:
            queryset = queryset.filter(
                Q(student__username__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(course__title__icontains=search)
            )
        return queryset


class StaffEnrolmentStatusView(APIView):
    permission_classes = [HasStaffPermission]
    required_permission = (
        PERMISSIONS["view_enrolments"],
        PERMISSIONS["manage_enrolments"],
    )

    def patch(self, request, pk):
        enrolment = get_object_or_404(Enrolment, pk=pk)
        serializer = EnrolmentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enrolment = change_enrolment_status(
            enrolment.pk,
            request.user,
            serializer.validated_data["status"],
            serializer.validated_data.get("decision_note", ""),
        )
        return Response(EnrolmentSerializer(enrolment).data)


class StaffSIWESApplicationListView(generics.ListAPIView):
    permission_classes = [HasStaffPermission]
    required_permission = PERMISSIONS["view_siwes"]
    serializer_class = StaffSIWESApplicationSerializer

    def get_queryset(self):
        queryset = SIWESApplication.objects.select_related(
            "student",
            "reviewed_by",
        )
        status_filter = self.request.query_params.get("status", "").strip()
        _validate_choice(status_filter, SIWESApplication.Status.choices, "status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(reference__icontains=search)
                | Q(student__username__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__email__icontains=search)
                | Q(institution__icontains=search)
            )
        return queryset


class StaffSIWESApplicationStatusView(APIView):
    permission_classes = [HasStaffPermission]
    required_permission = (
        PERMISSIONS["view_siwes"],
        PERMISSIONS["review_siwes"],
    )

    def patch(self, request, reference):
        application = get_object_or_404(
            SIWESApplication,
            reference=reference,
        )
        serializer = SIWESApplicationStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = transition_siwes_application(
            application.pk,
            request.user,
            serializer.validated_data["status"],
            serializer.validated_data.get("information_requested", ""),
        )
        return Response(
            StaffSIWESApplicationSerializer(application).data
        )


class StaffSIWESPlacementListCreateView(generics.ListCreateAPIView):
    serializer_class = SIWESPlacementAdminSerializer

    def get_permissions(self):
        self.required_permission = (
            PERMISSIONS["view_placements"]
            if self.request.method == "GET"
            else PERMISSIONS["add_placements"]
        )
        return [HasStaffPermission()]

    def get_serializer_class(self):
        if self.request.method == "GET":
            return StaffSIWESPlacementSerializer
        return SIWESPlacementAdminSerializer

    def get_queryset(self):
        queryset = SIWESPlacement.objects.select_related(
            "application__student",
            "application",
            "supervisor",
        ).prefetch_related("progress_updates__created_by")
        status_filter = self.request.query_params.get("status", "").strip()
        _validate_choice(status_filter, SIWESApplication.Status.choices, "status")
        if status_filter:
            queryset = queryset.filter(application__status=status_filter)
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(application__reference__icontains=search)
                | Q(application__student__username__icontains=search)
                | Q(application__student__first_name__icontains=search)
                | Q(application__student__last_name__icontains=search)
                | Q(application__institution__icontains=search)
                | Q(organization__icontains=search)
            )
        return queryset


class StaffSIWESPlacementDetailView(generics.RetrieveUpdateAPIView):
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_permission = (
            (PERMISSIONS["view_placements"], PERMISSIONS["change_placements"])
            if self.request.method == "PATCH"
            else PERMISSIONS["view_placements"]
        )
        return [HasStaffPermission()]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return StaffSIWESPlacementUpdateSerializer
        return StaffSIWESPlacementSerializer

    def get_queryset(self):
        return SIWESPlacement.objects.select_related(
            "application__student",
            "application",
            "supervisor",
        ).prefetch_related("progress_updates__created_by")


class StaffScheduleListCreateView(generics.ListCreateAPIView):
    permission_classes = [HasStaffPermission]
    serializer_class = TrainingScheduleSerializer

    def get_permissions(self):
        self.required_permission = (
            PERMISSIONS["view_schedules"]
            if self.request.method == "GET"
            else PERMISSIONS["add_schedules"]
        )
        return [HasStaffPermission()]

    def get_queryset(self):
        queryset = TrainingSchedule.objects.select_related("course", "instructor")
        status_filter = self.request.query_params.get("status", "").strip()
        _validate_choice(status_filter, TrainingSchedule.Status.choices, "status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        course = self.request.query_params.get("course", "").strip()
        programme = self.request.query_params.get("programme", "").strip()
        if course:
            queryset = queryset.filter(course__slug=course)
        if programme:
            queryset = queryset.filter(course__programme__slug=programme)
        return queryset


class StaffScheduleDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [HasStaffPermission]
    serializer_class = TrainingScheduleSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_permission = (
            (PERMISSIONS["view_schedules"], PERMISSIONS["change_schedules"])
            if self.request.method == "PATCH"
            else PERMISSIONS["view_schedules"]
        )
        return [HasStaffPermission()]

    def get_queryset(self):
        return TrainingSchedule.objects.select_related("course", "instructor")


class StaffOperationalReportsView(APIView):
    permission_classes = [IsStaffPortalUser]

    def get(self, request):
        reports = {}
        if _has(request.user, "view_enrolments"):
            reports["enrolments_by_status"] = list(
                Enrolment.objects.values("status")
                .annotate(total=Count("pk"))
                .order_by("status")
            )
            if _has(request.user, "view_courses"):
                reports["programme_participation"] = list(
                    Enrolment.objects.values(
                        "course__programme__title",
                        "course__programme__slug",
                    )
                    .annotate(total=Count("student_id", distinct=True))
                    .order_by("course__programme__title")
                )
        if _has(request.user, "view_siwes"):
            reports["siwes_by_status"] = list(
                SIWESApplication.objects.values("status")
                .annotate(total=Count("pk"))
                .order_by("status")
            )
        if _has(request.user, "view_attendance"):
            reports["attendance_by_status"] = list(
                AttendanceRecord.objects.values("status")
                .annotate(total=Count("pk"))
                .order_by("status")
            )
        if _has(request.user, "view_schedules"):
            reports["upcoming_sessions_by_programme"] = list(
                TrainingSchedule.objects.filter(
                    date__gte=timezone.localdate(),
                    status=TrainingSchedule.Status.SCHEDULED,
                )
                .values("course__programme__title")
                .annotate(total=Count("pk"))
                .order_by("course__programme__title")
            )
        return Response(reports)
