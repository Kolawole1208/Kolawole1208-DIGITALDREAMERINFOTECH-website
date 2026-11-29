from django.contrib.auth import get_user_model
from django.core.validators import FileExtensionValidator
from rest_framework import serializers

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
from .services import course_progress
from .validators import validate_pdf_document

User = get_user_model()


class TrainingProgrammeSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrainingProgramme
        fields = (
            "id",
            "title",
            "slug",
            "description",
            "category",
            "duration",
            "delivery_method",
            "fee",
            "fee_currency",
            "available_start_date",
            "available_end_date",
            "maximum_students",
            "registration_deadline",
            "is_active",
            "is_published",
            "archived_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "archived_at", "created_at", "updated_at")

    def validate(self, attrs):
        start = attrs.get(
            "available_start_date",
            getattr(self.instance, "available_start_date", None),
        )
        end = attrs.get(
            "available_end_date",
            getattr(self.instance, "available_end_date", None),
        )
        deadline = attrs.get(
            "registration_deadline",
            getattr(self.instance, "registration_deadline", None),
        )
        if start and end and end < start:
            raise serializers.ValidationError(
                {"available_end_date": "End date must be on or after the start date."}
            )
        if deadline and start and deadline > start:
            raise serializers.ValidationError(
                {"registration_deadline": "Registration must close before the programme starts."}
            )
        return attrs


class CourseInstructorSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = CourseAssignment
        fields = ("name",)

    def get_name(self, obj):
        return obj.user.get_full_name() or obj.user.username


class CourseListSerializer(serializers.ModelSerializer):
    programme_title = serializers.CharField(source="programme.title", read_only=True)
    instructors = CourseInstructorSerializer(
        source="assignments",
        many=True,
        read_only=True,
    )

    class Meta:
        model = Course
        fields = (
            "id",
            "title",
            "slug",
            "programme",
            "programme_title",
            "description",
            "learning_objectives",
            "duration_hours",
            "level",
            "maximum_students",
            "instructors",
        )


class InstructorCourseSerializer(CourseListSerializer):
    can_manage_materials = serializers.SerializerMethodField()
    can_manage_attendance = serializers.SerializerMethodField()
    can_manage_progress = serializers.SerializerMethodField()

    class Meta(CourseListSerializer.Meta):
        fields = CourseListSerializer.Meta.fields + (
            "can_manage_materials",
            "can_manage_attendance",
            "can_manage_progress",
        )

    def _assignment(self, obj):
        request = self.context.get("request")
        if not request:
            return None
        return next(
            (
                assignment
                for assignment in obj.assignments.all()
                if assignment.user_id == request.user.pk
            ),
            None,
        )

    def get_can_manage_materials(self, obj):
        request = self.context.get("request")
        if not request:
            return False
        return is_platform_administrator(request.user) or (
            request.user.role == User.Role.INSTRUCTOR
            and self._assignment(obj) is not None
        )

    def get_can_manage_attendance(self, obj):
        request = self.context.get("request")
        if request and is_platform_administrator(request.user):
            return True
        assignment = self._assignment(obj)
        return bool(assignment and assignment.can_manage_attendance)

    def get_can_manage_progress(self, obj):
        request = self.context.get("request")
        if request and is_platform_administrator(request.user):
            return True
        assignment = self._assignment(obj)
        return bool(assignment and assignment.can_manage_progress)


class CourseManagementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = (
            "id",
            "programme",
            "title",
            "slug",
            "description",
            "learning_objectives",
            "duration_hours",
            "level",
            "maximum_students",
            "is_published",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class LessonSerializer(serializers.ModelSerializer):
    document_url = serializers.SerializerMethodField()

    class Meta:
        model = Lesson
        fields = (
            "id",
            "title",
            "position",
            "text_content",
            "document_url",
            "resource_url",
            "video_url",
            "practical_exercise",
        )

    def get_document_url(self, obj):
        if not obj.pdf_document:
            return None
        request = self.context.get("request")
        url = obj.pdf_document.url
        return request.build_absolute_uri(url) if request else url

    def validate(self, attrs):
        content = attrs.get("text_content", getattr(self.instance, "text_content", ""))
        resource_url = attrs.get(
            "resource_url",
            getattr(self.instance, "resource_url", ""),
        )
        video_url = attrs.get("video_url", getattr(self.instance, "video_url", ""))
        exercise = attrs.get(
            "practical_exercise",
            getattr(self.instance, "practical_exercise", ""),
        )
        pdf = attrs.get("pdf_document", getattr(self.instance, "pdf_document", None))
        if not any((content.strip(), bool(pdf), bool(resource_url), bool(video_url), exercise.strip())):
            raise serializers.ValidationError(
                "A lesson must contain material, a resource link, or a practical exercise."
            )
        return attrs


class CourseModuleSerializer(serializers.ModelSerializer):
    lessons = LessonSerializer(many=True, read_only=True)

    class Meta:
        model = CourseModule
        fields = ("id", "title", "description", "position", "lessons")


class CourseModuleManagementSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseModule
        fields = ("id", "course", "title", "description", "position", "created_at", "updated_at")
        read_only_fields = ("id", "course", "created_at", "updated_at")


class LessonManagementSerializer(serializers.ModelSerializer):
    pdf_document = serializers.FileField(
        required=False,
        allow_null=True,
        write_only=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["pdf"]),
            validate_pdf_document,
        ],
    )
    document_url = serializers.SerializerMethodField()

    class Meta:
        model = Lesson
        fields = (
            "id",
            "title",
            "position",
            "text_content",
            "pdf_document",
            "document_url",
            "resource_url",
            "video_url",
            "practical_exercise",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "document_url", "created_at", "updated_at")

    def get_document_url(self, obj):
        if not obj.pdf_document:
            return None
        request = self.context.get("request")
        url = obj.pdf_document.url
        return request.build_absolute_uri(url) if request else url

    def validate(self, attrs):
        values = {
            "text_content": attrs.get(
                "text_content",
                getattr(self.instance, "text_content", ""),
            ),
            "resource_url": attrs.get(
                "resource_url",
                getattr(self.instance, "resource_url", ""),
            ),
            "video_url": attrs.get(
                "video_url",
                getattr(self.instance, "video_url", ""),
            ),
            "practical_exercise": attrs.get(
                "practical_exercise",
                getattr(self.instance, "practical_exercise", ""),
            ),
            "pdf_document": attrs.get(
                "pdf_document",
                getattr(self.instance, "pdf_document", None),
            ),
        }
        if not any(
            (
                values["text_content"].strip(),
                bool(values["pdf_document"]),
                bool(values["resource_url"]),
                bool(values["video_url"]),
                values["practical_exercise"].strip(),
            )
        ):
            raise serializers.ValidationError(
                "A lesson must contain material, a resource link, or a practical exercise."
            )
        return attrs


class CourseContentSerializer(CourseListSerializer):
    modules = CourseModuleSerializer(many=True, read_only=True)

    class Meta(CourseListSerializer.Meta):
        fields = CourseListSerializer.Meta.fields + ("modules",)


class EnrolmentRequestSerializer(serializers.Serializer):
    course = serializers.SlugRelatedField(
        slug_field="slug",
        queryset=Course.objects.all(),
    )
    request_note = serializers.CharField(required=False, allow_blank=True, max_length=3000)


class EnrolmentSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source="course.title", read_only=True)
    course_slug = serializers.CharField(source="course.slug", read_only=True)
    programme_title = serializers.CharField(source="course.programme.title", read_only=True)
    student_name = serializers.SerializerMethodField()

    class Meta:
        model = Enrolment
        fields = (
            "id",
            "student_name",
            "course",
            "course_title",
            "course_slug",
            "programme_title",
            "status",
            "request_note",
            "decision_note",
            "requested_at",
            "reviewed_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "status",
            "decision_note",
            "requested_at",
            "reviewed_at",
            "updated_at",
        )

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.username


class InstructorEnrolmentSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    student_name = serializers.SerializerMethodField()
    student_email = serializers.EmailField(source="student.email", read_only=True)
    student_profile = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="course.title", read_only=True)
    course_slug = serializers.CharField(source="course.slug", read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Enrolment
        fields = (
            "id",
            "student_id",
            "student_name",
            "student_email",
            "student_profile",
            "course",
            "course_title",
            "course_slug",
            "status",
            "requested_at",
            "progress",
        )
        read_only_fields = fields

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.username

    def get_student_profile(self, obj):
        profile = getattr(obj.student, "student_profile", None)
        if profile is None:
            return None
        return {
            "institution": profile.institution,
            "department": profile.department,
            "course_of_study": profile.course_of_study,
        }

    def get_progress(self, obj):
        return course_progress(obj)


class EnrolmentStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Enrolment.Status.choices)
    decision_note = serializers.CharField(required=False, allow_blank=True, max_length=3000)


class TrainingScheduleSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source="course.title", read_only=True)
    instructor_name = serializers.SerializerMethodField()

    class Meta:
        model = TrainingSchedule
        fields = (
            "id",
            "course",
            "course_title",
            "date",
            "start_time",
            "end_time",
            "location",
            "meeting_url",
            "instructor",
            "instructor_name",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def get_instructor_name(self, obj):
        if not obj.instructor:
            return None
        return obj.instructor.get_full_name() or obj.instructor.username

    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if start and end and end <= start:
            raise serializers.ValidationError(
                {"end_time": "End time must be after start time."}
            )
        course = attrs.get("course", getattr(self.instance, "course", None))
        instructor = attrs.get("instructor", getattr(self.instance, "instructor", None))
        if instructor and course and not CourseAssignment.objects.filter(
            course=course,
            user=instructor,
        ).exists():
            raise serializers.ValidationError(
                {"instructor": "Assign the instructor to this course first."}
            )
        return attrs


class AttendanceRecordSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="schedule.course.title", read_only=True)
    schedule_date = serializers.DateField(source="schedule.date", read_only=True)

    class Meta:
        model = AttendanceRecord
        fields = (
            "id",
            "schedule",
            "schedule_date",
            "course_title",
            "enrolment",
            "student_name",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def get_student_name(self, obj):
        student = obj.enrolment.student
        return student.get_full_name() or student.username


class AttendanceInputSerializer(serializers.Serializer):
    enrolment = serializers.PrimaryKeyRelatedField(queryset=Enrolment.objects.all())
    status = serializers.ChoiceField(choices=AttendanceRecord.Status.choices)


class LessonProgressSerializer(serializers.ModelSerializer):
    lesson_title = serializers.CharField(source="lesson.title", read_only=True)
    course_title = serializers.CharField(
        source="lesson.module.course.title",
        read_only=True,
    )

    class Meta:
        model = LessonProgress
        fields = (
            "id",
            "enrolment",
            "lesson",
            "lesson_title",
            "course_title",
            "status",
            "updated_at",
        )
        read_only_fields = ("id", "enrolment", "lesson", "updated_at")


class LessonProgressUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=LessonProgress.Status.choices)


class InstructorLessonProgressInputSerializer(serializers.Serializer):
    enrolment = serializers.PrimaryKeyRelatedField(queryset=Enrolment.objects.all())
    lesson = serializers.PrimaryKeyRelatedField(queryset=Lesson.objects.all())
    status = serializers.ChoiceField(choices=LessonProgress.Status.choices)


class CourseProgressSerializer(serializers.Serializer):
    course_id = serializers.IntegerField()
    course_title = serializers.CharField()
    enrolment_status = serializers.CharField()
    lesson_progress_available = serializers.BooleanField()
    lessons_completed = serializers.IntegerField()
    lessons_total = serializers.IntegerField()
    lesson_completion_percentage = serializers.FloatField(allow_null=True)
    attendance_available = serializers.BooleanField()
    attendance_percentage = serializers.FloatField(allow_null=True)


class CourseAssignmentSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="course.title", read_only=True)

    class Meta:
        model = CourseAssignment
        fields = (
            "id",
            "course",
            "course_title",
            "user",
            "user_name",
            "can_manage_attendance",
            "can_manage_progress",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def get_user_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    def validate_user(self, user):
        if user.role not in (User.Role.INSTRUCTOR, User.Role.STAFF):
            raise serializers.ValidationError(
                "Only instructor or staff accounts can be assigned."
            )
        if not user.is_active:
            raise serializers.ValidationError("Inactive accounts cannot be assigned.")
        return user
