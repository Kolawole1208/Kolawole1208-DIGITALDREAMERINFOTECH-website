from django.db.models import Count, Q
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.permissions import (
    HasRequiredRole,
    IsPlatformAdministrator,
    is_platform_administrator,
)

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
from .permissions import IsTrainingUser, has_course_assignment, has_course_enrolment
from .serializers import (
    AttendanceInputSerializer,
    AttendanceRecordSerializer,
    CourseContentSerializer,
    CourseListSerializer,
    CourseManagementSerializer,
    CourseModuleManagementSerializer,
    CourseProgressSerializer,
    CourseAssignmentSerializer,
    EnrolmentRequestSerializer,
    EnrolmentSerializer,
    EnrolmentStatusSerializer,
    InstructorLessonProgressInputSerializer,
    InstructorCourseSerializer,
    InstructorEnrolmentSerializer,
    LessonManagementSerializer,
    LessonProgressSerializer,
    LessonProgressUpdateSerializer,
    TrainingProgrammeSerializer,
    TrainingScheduleSerializer,
)
from .services import (
    COURSE_ACCESS_STATUSES,
    change_enrolment_status,
    course_progress,
    request_enrolment,
    withdraw_enrolment,
)

def published_programmes():
    return TrainingProgramme.objects.filter(
        is_active=True,
        is_published=True,
        archived_at__isnull=True,
    )


def published_courses():
    return Course.objects.filter(
        is_published=True,
        programme__is_active=True,
        programme__is_published=True,
        programme__archived_at__isnull=True,
    ).select_related("programme").prefetch_related("assignments__user")


def instructor_course_queryset(user):
    if is_platform_administrator(user):
        return Course.objects.all()
    if user.role != User.Role.INSTRUCTOR:
        raise PermissionDenied("Only instructors can use the instructor portal.")
    return Course.objects.filter(assignments__user=user)


def instructor_course_or_404(user, course_id):
    if is_platform_administrator(user):
        return get_object_or_404(Course, pk=course_id)
    if user.role != User.Role.INSTRUCTOR:
        raise PermissionDenied("Only instructors can manage assigned course materials.")
    return get_object_or_404(
        Course.objects.filter(assignments__user=user),
        pk=course_id,
    )


class ProgrammeListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TrainingProgrammeSerializer

    def get_queryset(self):
        if self.request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can browse training programmes.")
        return published_programmes()


class ProgrammeDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TrainingProgrammeSerializer
    lookup_field = "slug"

    def get_queryset(self):
        if self.request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can browse training programmes.")
        return published_programmes()


class CourseListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CourseListSerializer

    def get_queryset(self):
        if self.request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can browse available courses.")
        return published_courses()


class CourseDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CourseListSerializer
    lookup_field = "slug"

    def get_queryset(self):
        if self.request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can browse available courses.")
        return published_courses()


class CourseContentView(APIView):
    permission_classes = [IsTrainingUser]

    def get(self, request, slug):
        course = get_object_or_404(
            Course.objects.select_related("programme").prefetch_related(
                "assignments__user",
                "modules__lessons",
            ),
            slug=slug,
        )
        user = request.user
        allowed = is_platform_administrator(user)
        if user.role == User.Role.STUDENT:
            allowed = has_course_enrolment(
                user,
                course,
                statuses=COURSE_ACCESS_STATUSES,
            )
        elif user.role in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            allowed = has_course_assignment(user, course)
        if not allowed:
            raise PermissionDenied("Course materials are available only to enrolled students and assigned staff.")
        return Response(CourseContentSerializer(course, context={"request": request}).data)


class StudentEnrolmentListCreateView(APIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]

    def get(self, request):
        enrolments = Enrolment.objects.filter(student=request.user).select_related(
            "course__programme"
        )
        return Response(
            EnrolmentSerializer(enrolments, many=True, context={"request": request}).data
        )

    def post(self, request):
        serializer = EnrolmentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enrolment = request_enrolment(
            request.user,
            serializer.validated_data["course"],
            serializer.validated_data.get("request_note", ""),
        )
        return Response(
            EnrolmentSerializer(enrolment, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class StudentMyCoursesView(generics.ListAPIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]
    serializer_class = EnrolmentSerializer

    def get_queryset(self):
        return Enrolment.objects.filter(
            student=self.request.user,
            status__in=COURSE_ACCESS_STATUSES,
        ).select_related("course__programme")


class StudentEnrolmentWithdrawView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can withdraw their own enrolments.")
        enrolment = get_object_or_404(
            Enrolment.objects.select_related("course__programme"),
            pk=pk,
            student=request.user,
        )
        enrolment = withdraw_enrolment(enrolment)
        return Response(EnrolmentSerializer(enrolment).data)


class StudentScheduleListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TrainingScheduleSerializer

    def get_queryset(self):
        if self.request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can view their personal schedule.")
        enrolments = Enrolment.objects.filter(
            student=self.request.user,
            status__in=COURSE_ACCESS_STATUSES,
        ).values("course_id")
        return TrainingSchedule.objects.filter(course_id__in=enrolments).select_related(
            "course",
            "instructor",
        )


class AttendanceListView(generics.ListAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = AttendanceRecordSerializer

    def get_queryset(self):
        user = self.request.user
        queryset = AttendanceRecord.objects.select_related(
            "schedule__course",
            "enrolment__student",
        )
        if is_platform_administrator(user):
            return queryset
        if user.role == User.Role.STUDENT:
            return queryset.filter(enrolment__student=user)
        if user.role in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            return queryset.filter(schedule__course__assignments__user=user)
        raise PermissionDenied("Your account cannot view training attendance.")


class StudentProgressListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CourseProgressSerializer

    def get_queryset(self):
        if self.request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can view personal learning progress.")
        return Enrolment.objects.filter(
            student=self.request.user,
            status__in=COURSE_ACCESS_STATUSES,
        ).select_related("course")

    def list(self, request, *args, **kwargs):
        return Response(
            [course_progress(enrolment) for enrolment in self.get_queryset()]
        )


class StudentLessonProgressView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def put(self, request, lesson_id):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can update their own lesson progress.")
        lesson = get_object_or_404(
            Lesson.objects.select_related("module__course"),
            pk=lesson_id,
        )
        enrolment = get_object_or_404(
            Enrolment,
            student=request.user,
            course=lesson.module.course,
            status__in=(Enrolment.Status.APPROVED, Enrolment.Status.ACTIVE),
        )
        serializer = LessonProgressUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        progress, _ = LessonProgress.objects.update_or_create(
            enrolment=enrolment,
            lesson=lesson,
            defaults={
                "status": serializer.validated_data["status"],
                "updated_by": request.user,
            },
        )
        return Response(LessonProgressSerializer(progress).data)


class StudentLessonProgressListView(generics.ListAPIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]
    serializer_class = LessonProgressSerializer

    def get_queryset(self):
        return LessonProgress.objects.filter(
            enrolment__student=self.request.user
        ).select_related(
            "enrolment",
            "lesson__module__course",
        )


class AssignedCourseListView(generics.ListAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = InstructorCourseSerializer

    def get_queryset(self):
        user = self.request.user
        if is_platform_administrator(user):
            return Course.objects.select_related("programme").prefetch_related(
                "assignments__user"
            )
        if user.role not in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            raise PermissionDenied("Only assigned instructors or staff can view this list.")
        return Course.objects.filter(assignments__user=user).select_related(
            "programme"
        ).prefetch_related("assignments__user")


class InstructorDashboardView(APIView):
    permission_classes = [IsTrainingUser]

    def get(self, request):
        courses = list(
            instructor_course_queryset(request.user)
            .select_related("programme")
            .prefetch_related("assignments__user")
            .annotate(
                enrolled_students=Count(
                    "enrolments__student_id",
                    filter=Q(enrolments__status__in=COURSE_ACCESS_STATUSES),
                    distinct=True,
                ),
                completed_students=Count(
                    "enrolments__student_id",
                    filter=Q(enrolments__status=Enrolment.Status.COMPLETED),
                    distinct=True,
                ),
                lesson_progress_records=Count(
                    "enrolments__lesson_progress__pk",
                    filter=Q(enrolments__status__in=COURSE_ACCESS_STATUSES),
                    distinct=True,
                ),
                completed_lessons=Count(
                    "enrolments__lesson_progress__pk",
                    filter=(
                        Q(enrolments__status__in=COURSE_ACCESS_STATUSES)
                        & Q(
                            enrolments__lesson_progress__status=LessonProgress.Status.COMPLETED
                        )
                    ),
                    distinct=True,
                ),
                attendance_records=Count(
                    "enrolments__attendance_records__pk",
                    filter=Q(enrolments__status__in=COURSE_ACCESS_STATUSES),
                    distinct=True,
                ),
            )
        )
        course_ids = [course.pk for course in courses]
        today = timezone.localdate()
        upcoming_queryset = TrainingSchedule.objects.filter(
            course_id__in=course_ids,
            date__gte=today,
            status=TrainingSchedule.Status.SCHEDULED,
        )
        upcoming_count = upcoming_queryset.count()
        upcoming = upcoming_queryset.select_related("course", "instructor")[:10]
        attendance_attention = list(
            TrainingSchedule.objects.filter(
                course_id__in=course_ids,
                date__lt=today,
                status=TrainingSchedule.Status.SCHEDULED,
            )
            .select_related("course")
            .annotate(
                expected_students=Count(
                    "course__enrolments__student_id",
                    filter=Q(
                        course__enrolments__status__in=COURSE_ACCESS_STATUSES
                    ),
                    distinct=True,
                ),
                recorded_students=Count(
                    "attendance_records__enrolment_id",
                    filter=Q(
                        attendance_records__enrolment__status__in=COURSE_ACCESS_STATUSES
                    ),
                    distinct=True,
                ),
            )
            .order_by("-date", "-start_time")[:20]
        )
        attention_rows = [
            {
                "schedule_id": schedule.pk,
                "course_title": schedule.course.title,
                "date": schedule.date,
                "missing_students": max(
                    schedule.expected_students - schedule.recorded_students,
                    0,
                ),
            }
            for schedule in attendance_attention
            if schedule.expected_students > schedule.recorded_students
        ]

        recent_activity = []
        attendance = (
            AttendanceRecord.objects.filter(schedule__course_id__in=course_ids)
            .select_related("schedule__course", "enrolment__student")
            .order_by("-updated_at")[:5]
        )
        for record in attendance:
            recent_activity.append(
                {
                    "kind": "attendance",
                    "course": record.schedule.course.title,
                    "student": (
                        record.enrolment.student.get_full_name()
                        or record.enrolment.student.username
                    ),
                    "detail": record.get_status_display(),
                    "date": record.updated_at,
                }
            )
        progress = (
            LessonProgress.objects.filter(
                lesson__module__course_id__in=course_ids,
                enrolment__status__in=COURSE_ACCESS_STATUSES,
            )
            .select_related(
                "lesson__module__course",
                "enrolment__student",
            )
            .order_by("-updated_at")[:5]
        )
        for record in progress:
            recent_activity.append(
                {
                    "kind": "lesson progress",
                    "course": record.lesson.module.course.title,
                    "student": (
                        record.enrolment.student.get_full_name()
                        or record.enrolment.student.username
                    ),
                    "detail": record.get_status_display(),
                    "date": record.updated_at,
                }
            )
        recent_activity.sort(key=lambda activity: activity["date"], reverse=True)

        return Response(
            {
                "summary": {
                    "assigned_courses": len(courses),
                    "enrolled_students": Enrolment.objects.filter(
                        course_id__in=course_ids,
                        status__in=COURSE_ACCESS_STATUSES,
                    )
                    .values("student_id")
                    .distinct()
                    .count(),
                    "upcoming_classes": upcoming_count,
                    "attendance_needing_attention": sum(
                        row["missing_students"] for row in attention_rows
                    ),
                },
                "courses": InstructorCourseSerializer(
                    courses,
                    many=True,
                    context={"request": request},
                ).data,
                "course_progress": [
                    {
                        "course_id": course.pk,
                        "course_title": course.title,
                        "enrolled_students": course.enrolled_students,
                        "completed_students": course.completed_students,
                        "lesson_progress_records": course.lesson_progress_records,
                        "completed_lessons": course.completed_lessons,
                        "attendance_records": course.attendance_records,
                    }
                    for course in courses
                ],
                "upcoming_classes": TrainingScheduleSerializer(
                    upcoming,
                    many=True,
                    context={"request": request},
                ).data,
                "attendance_attention": attention_rows,
                "recent_activity": recent_activity[:5],
            }
        )


class InstructorStudentListView(generics.ListAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = InstructorEnrolmentSerializer

    def get_queryset(self):
        user = self.request.user
        courses = instructor_course_queryset(user)
        queryset = Enrolment.objects.filter(
            course__in=courses,
            status__in=COURSE_ACCESS_STATUSES,
        ).select_related(
            "course",
            "student",
            "student__student_profile",
        )
        course_slug = self.request.query_params.get("course")
        search = self.request.query_params.get("search", "").strip()
        if course_slug:
            queryset = queryset.filter(course__slug=course_slug)
        if search:
            queryset = queryset.filter(
                Q(student__username__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__email__icontains=search)
            )
        return queryset


class InstructorScheduleListView(generics.ListAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = TrainingScheduleSerializer

    def get_queryset(self):
        courses = instructor_course_queryset(self.request.user)
        return TrainingSchedule.objects.filter(course__in=courses).select_related(
            "course",
            "instructor",
        )


class InstructorModuleListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = CourseModuleManagementSerializer

    def get_queryset(self):
        course = instructor_course_or_404(
            self.request.user,
            self.kwargs["course_id"],
        )
        return CourseModule.objects.filter(course=course)

    def perform_create(self, serializer):
        course = instructor_course_or_404(
            self.request.user,
            self.kwargs["course_id"],
        )
        serializer.save(course=course)


class InstructorModuleDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = CourseModuleManagementSerializer
    http_method_names = ["get", "patch", "put", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        if is_platform_administrator(user):
            return CourseModule.objects.all()
        if user.role != User.Role.INSTRUCTOR:
            raise PermissionDenied("Only instructors can manage assigned course materials.")
        return CourseModule.objects.filter(course__assignments__user=user)


class InstructorLessonListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = LessonManagementSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        module = get_object_or_404(
            CourseModule.objects.filter(
                course__in=instructor_course_queryset(self.request.user)
            ),
            pk=self.kwargs["module_id"],
        )
        return Lesson.objects.filter(module=module).select_related("module__course")

    def perform_create(self, serializer):
        module = get_object_or_404(
            CourseModule.objects.filter(
                course__in=instructor_course_queryset(self.request.user)
            ),
            pk=self.kwargs["module_id"],
        )
        serializer.save(module=module)


class InstructorLessonDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = LessonManagementSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ["get", "patch", "put", "head", "options"]

    def get_queryset(self):
        return Lesson.objects.filter(
            module__course__in=instructor_course_queryset(self.request.user)
        ).select_related("module__course")


class AssignedEnrolmentListView(generics.ListAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = EnrolmentSerializer

    def get_queryset(self):
        user = self.request.user
        if is_platform_administrator(user):
            return Enrolment.objects.select_related("course__programme", "student")
        if user.role not in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            raise PermissionDenied("Only assigned instructors or staff can view course enrolments.")
        return Enrolment.objects.filter(
            course__assignments__user=user,
        ).select_related("course__programme", "student")


class ScheduleAttendanceView(APIView):
    permission_classes = [IsTrainingUser]

    def _schedule(self, request, schedule_id, *, for_update=False):
        schedule = get_object_or_404(
            TrainingSchedule.objects.select_related("course"),
            pk=schedule_id,
        )
        if not is_platform_administrator(request.user) and not has_course_assignment(
            request.user,
            schedule.course,
            "can_manage_attendance" if for_update else None,
        ):
            raise PermissionDenied(
                "Attendance is available only to assigned course staff, "
                "and updates require attendance permission."
            )
        return schedule

    def get(self, request, schedule_id):
        schedule = self._schedule(request, schedule_id)
        records = schedule.attendance_records.select_related(
            "schedule__course",
            "enrolment__student",
        )
        return Response(AttendanceRecordSerializer(records, many=True).data)

    @transaction.atomic
    def post(self, request, schedule_id):
        schedule = self._schedule(request, schedule_id, for_update=True)
        if schedule.status == TrainingSchedule.Status.CANCELLED:
            raise ValidationError({"schedule": "Attendance cannot be recorded for a cancelled session."})
        serializer = AttendanceInputSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        enrolment_ids = [
            item["enrolment"].pk for item in serializer.validated_data
        ]
        if len(enrolment_ids) != len(set(enrolment_ids)):
            raise ValidationError({"enrolments": "Submit each enrolment only once per schedule."})
        records = []
        for item in serializer.validated_data:
            enrolment = item["enrolment"]
            if enrolment.course_id != schedule.course_id:
                raise ValidationError(
                    {"enrolment": "The student is not enrolled in this scheduled course."}
                )
            if enrolment.status not in COURSE_ACCESS_STATUSES:
                raise ValidationError(
                    {"enrolment": "Attendance requires an approved course enrolment."}
                )
            record, _ = AttendanceRecord.objects.update_or_create(
                schedule=schedule,
                enrolment=enrolment,
                defaults={
                    "status": item["status"],
                    "recorded_by": request.user,
                },
            )
            records.append(record)
        return Response(
            AttendanceRecordSerializer(records, many=True).data,
            status=status.HTTP_200_OK,
        )


class InstructorLessonProgressView(generics.ListAPIView):
    permission_classes = [IsTrainingUser]
    serializer_class = LessonProgressSerializer

    def get_queryset(self):
        user = self.request.user
        if is_platform_administrator(user):
            return LessonProgress.objects.select_related(
                "enrolment__course",
                "enrolment__student",
                "lesson__module__course",
            )
        if user.role not in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            raise PermissionDenied("Only assigned course staff can view student progress.")
        return LessonProgress.objects.filter(
            lesson__module__course__assignments__user=user,
        ).select_related(
            "enrolment__course",
            "enrolment__student",
            "lesson__module__course",
        )

    def post(self, request):
        if is_platform_administrator(request.user):
            pass
        elif request.user.role not in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            raise PermissionDenied("Only assigned instructors or administrators can update student progress.")
        serializer = InstructorLessonProgressInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enrolment = get_object_or_404(
            Enrolment.objects.select_related("course"),
            pk=serializer.validated_data["enrolment"].pk,
        )
        lesson = get_object_or_404(
            Lesson.objects.select_related("module__course"),
            pk=serializer.validated_data["lesson"].pk,
        )
        if enrolment.course_id != lesson.module.course_id:
            raise ValidationError("The lesson must belong to the student's enrolled course.")
        if enrolment.status not in COURSE_ACCESS_STATUSES:
            raise ValidationError(
                {"enrolment": "Progress requires an approved course enrolment."}
            )
        if not is_platform_administrator(request.user) and not has_course_assignment(
            request.user,
            enrolment.course,
            "can_manage_progress",
        ):
            raise PermissionDenied("Progress can be managed only for assigned courses.")
        progress, _ = LessonProgress.objects.update_or_create(
            enrolment=enrolment,
            lesson=lesson,
            defaults={
                "status": serializer.validated_data["status"],
                "updated_by": request.user,
            },
        )
        return Response(
            LessonProgressSerializer(progress).data,
            status=status.HTTP_200_OK,
        )


class LessonDocumentView(APIView):
    permission_classes = [IsTrainingUser]

    def get(self, request, file_name):
        lesson = get_object_or_404(
            Lesson.objects.select_related("module__course"),
            pdf_document=file_name,
        )
        course = lesson.module.course
        user = request.user
        allowed = is_platform_administrator(user)
        if user.role == User.Role.STUDENT:
            allowed = has_course_enrolment(user, course, COURSE_ACCESS_STATUSES)
        elif user.role in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            allowed = has_course_assignment(user, course)
        if not allowed:
            raise PermissionDenied("This course document is not available to your account.")
        if not lesson.pdf_document.storage.exists(lesson.pdf_document.name):
            raise Http404
        response = FileResponse(
            lesson.pdf_document.open("rb"),
            as_attachment=True,
            filename=lesson.pdf_document.name.rsplit("/", 1)[-1],
            content_type="application/pdf",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class AdminProgrammeListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = TrainingProgrammeSerializer
    queryset = TrainingProgramme.objects.all()


class AdminProgrammeDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = TrainingProgrammeSerializer
    queryset = TrainingProgramme.objects.all()
    lookup_field = "slug"
    http_method_names = ["get", "patch", "put", "head", "options"]


class AdminProgrammeArchiveView(APIView):
    permission_classes = [IsPlatformAdministrator]

    def post(self, request, slug):
        programme = get_object_or_404(TrainingProgramme, slug=slug)
        if programme.archived_at is None:
            programme.archived_at = timezone.now()
            programme.save(update_fields=("archived_at", "is_active", "is_published", "updated_at"))
        return Response(TrainingProgrammeSerializer(programme).data)


class AdminCourseListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = CourseManagementSerializer
    queryset = Course.objects.select_related("programme")


class AdminCourseDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = CourseManagementSerializer
    queryset = Course.objects.select_related("programme")
    lookup_field = "slug"
    http_method_names = ["get", "patch", "put", "head", "options"]


class AdminModuleListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = CourseModuleManagementSerializer

    def get_queryset(self):
        return CourseModule.objects.filter(course_id=self.kwargs["course_id"])

    def perform_create(self, serializer):
        course = get_object_or_404(Course, pk=self.kwargs["course_id"])
        serializer.save(course=course)


class AdminModuleDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = CourseModuleManagementSerializer
    queryset = CourseModule.objects.all()
    http_method_names = ["get", "patch", "put", "head", "options"]


class AdminLessonListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = LessonManagementSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return Lesson.objects.filter(module_id=self.kwargs["module_id"]).select_related(
            "module__course"
        )

    def perform_create(self, serializer):
        module = get_object_or_404(CourseModule, pk=self.kwargs["module_id"])
        serializer.save(module=module)


class AdminLessonDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = LessonManagementSerializer
    queryset = Lesson.objects.select_related("module__course")
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ["get", "patch", "put", "head", "options"]


class AdminCourseAssignmentListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = CourseAssignmentSerializer
    queryset = CourseAssignment.objects.select_related("course", "user")


class AdminCourseAssignmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = CourseAssignmentSerializer
    queryset = CourseAssignment.objects.select_related("course", "user")


class AdminEnrolmentListView(generics.ListAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = EnrolmentSerializer
    queryset = Enrolment.objects.select_related("course__programme", "student")


class AdminEnrolmentStatusView(APIView):
    permission_classes = [IsPlatformAdministrator]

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


class AdminScheduleListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = TrainingScheduleSerializer
    queryset = TrainingSchedule.objects.select_related("course", "instructor")


class AdminScheduleDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = TrainingScheduleSerializer
    queryset = TrainingSchedule.objects.select_related("course", "instructor")
    http_method_names = ["get", "patch", "put", "head", "options"]


class AdminAttendanceListView(generics.ListAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = AttendanceRecordSerializer
    queryset = AttendanceRecord.objects.select_related(
        "schedule__course",
        "enrolment__student",
    )


class AdminProgressListView(generics.ListAPIView):
    permission_classes = [IsPlatformAdministrator]
    serializer_class = LessonProgressSerializer
    queryset = LessonProgress.objects.select_related(
        "enrolment__course",
        "enrolment__student",
        "lesson__module__course",
    )
