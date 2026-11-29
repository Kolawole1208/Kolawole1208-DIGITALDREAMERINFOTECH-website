import uuid
from pathlib import PurePath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from .validators import validate_https_url, validate_pdf_document


class PrivateTrainingStorage(FileSystemStorage):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("location", settings.BASE_DIR / "private_uploads")
        kwargs.setdefault("base_url", "/api/v1/training/lessons/documents/")
        super().__init__(*args, **kwargs)


private_training_storage = PrivateTrainingStorage()


def lesson_document_path(instance, filename):
    suffix = PurePath(filename).suffix.lower()
    return (
        f"course-{instance.module.course_id}/module-{instance.module_id}/"
        f"{uuid.uuid4().hex}{suffix}"
    )


def unique_slug(instance, value):
    base_slug = slugify(value) or "course"
    candidate = base_slug
    suffix = 2
    model = type(instance)
    while model.objects.exclude(pk=instance.pk).filter(slug=candidate).exists():
        candidate = f"{base_slug}-{suffix}"
        suffix += 1
    return candidate


class TrainingProgramme(models.Model):
    class Category(models.TextChoices):
        CLOUD_DEVOPS = "cloud_devops", "Cloud and DevOps"
        PROGRAMMING = "programming", "Programming"
        WEB_DEVELOPMENT = "web_development", "Web development"
        ARTIFICIAL_INTELLIGENCE = "artificial_intelligence", "Artificial intelligence"
        CYBERSECURITY = "cybersecurity", "Cybersecurity"
        VERSION_CONTROL = "version_control", "Git and GitHub"
        CERTIFICATION = "certification", "Certification preparation"
        OTHER = "other", "Other"

    class DeliveryMethod(models.TextChoices):
        PHYSICAL = "physical", "Physical"
        ONLINE = "online", "Online"
        HYBRID = "hybrid", "Hybrid"

    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    description = models.TextField()
    category = models.CharField(max_length=32, choices=Category.choices)
    duration = models.CharField(max_length=120)
    delivery_method = models.CharField(max_length=12, choices=DeliveryMethod.choices)
    fee = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    fee_currency = models.CharField(max_length=3, default="NGN")
    available_start_date = models.DateField(null=True, blank=True)
    available_end_date = models.DateField(null=True, blank=True)
    maximum_students = models.PositiveIntegerField(null=True, blank=True)
    registration_deadline = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_published = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        constraints = [
            models.CheckConstraint(
                condition=Q(fee__isnull=True) | Q(fee__gte=0),
                name="training_programme_fee_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(maximum_students__isnull=True) | Q(maximum_students__gte=1),
                name="training_programme_capacity_positive",
            ),
        ]

    def clean(self):
        errors = {}
        if (
            self.available_start_date
            and self.available_end_date
            and self.available_end_date < self.available_start_date
        ):
            errors["available_end_date"] = "End date must be on or after the start date."
        if (
            self.registration_deadline
            and self.available_start_date
            and self.registration_deadline > self.available_start_date
        ):
            errors["registration_deadline"] = (
                "Registration must close on or before the available start date."
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        if self.archived_at:
            self.is_active = False
            self.is_published = False
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Course(models.Model):
    class Level(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    programme = models.ForeignKey(
        TrainingProgramme,
        on_delete=models.PROTECT,
        related_name="courses",
    )
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    description = models.TextField()
    learning_objectives = models.TextField(blank=True)
    duration_hours = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    level = models.CharField(max_length=16, choices=Level.choices)
    maximum_students = models.PositiveIntegerField(null=True, blank=True)
    is_published = models.BooleanField(default=False)
    instructors = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="CourseAssignment",
        related_name="training_course_assignments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["programme__title", "title"]
        constraints = [
            models.CheckConstraint(
                condition=Q(maximum_students__isnull=True) | Q(maximum_students__gte=1),
                name="training_course_capacity_positive",
            )
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class CourseAssignment(models.Model):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="assignments",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="course_assignments",
        limit_choices_to={"role__in": ("instructor", "staff")},
    )
    can_manage_attendance = models.BooleanField(default=False)
    can_manage_progress = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["course__title", "user__last_name", "user__first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=("course", "user"),
                name="training_course_assignment_unique",
            )
        ]

    def clean(self):
        if self.user_id and self.user.role not in {"instructor", "staff"}:
            raise ValidationError(
                {"user": "Only instructor or staff accounts can be assigned to courses."}
            )

    def __str__(self):
        return f"{self.user} — {self.course}"


class CourseModule(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="modules")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["course", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=("course", "position"),
                name="training_module_position_unique",
            )
        ]

    def __str__(self):
        return f"{self.course}: {self.title}"


class Lesson(models.Model):
    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=180)
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    text_content = models.TextField(blank=True)
    pdf_document = models.FileField(
        upload_to=lesson_document_path,
        storage=private_training_storage,
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["pdf"]),
            validate_pdf_document,
        ],
    )
    resource_url = models.URLField(
        blank=True,
        validators=[validate_https_url],
        help_text="Optional approved external resource URL (HTTPS only).",
    )
    video_url = models.URLField(
        blank=True,
        validators=[validate_https_url],
        help_text="Optional approved video URL (HTTPS only).",
    )
    practical_exercise = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["module", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=("module", "position"),
                name="training_lesson_position_unique",
            )
        ]

    def clean(self):
        if not any(
            (
                self.text_content.strip(),
                bool(self.pdf_document),
                bool(self.resource_url),
                bool(self.video_url),
                self.practical_exercise.strip(),
            )
        ):
            raise ValidationError(
                "Add lesson content, a PDF, a resource/video link, or a practical exercise."
            )

    def __str__(self):
        return f"{self.module}: {self.title}"


class Enrolment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="training_enrolments",
        limit_choices_to={"role": "student"},
    )
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="enrolments")
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    request_note = models.TextField(blank=True)
    decision_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_training_enrolments",
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]
        constraints = [
            models.UniqueConstraint(
                fields=("student", "course"),
                name="training_student_course_enrolment_unique",
            )
        ]

    def clean(self):
        if self.student_id and self.student.role != "student":
            raise ValidationError({"student": "Enrolments must belong to a student account."})

    def __str__(self):
        return f"{self.student} — {self.course} ({self.get_status_display()})"


class TrainingSchedule(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="schedules")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    location = models.CharField(max_length=240, blank=True)
    meeting_url = models.URLField(blank=True, validators=[validate_https_url])
    instructor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="training_schedules",
        limit_choices_to={"role": "instructor"},
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date", "start_time", "course__title"]

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "End time must be after start time."})
        if self.instructor_id and not CourseAssignment.objects.filter(
            course_id=self.course_id,
            user_id=self.instructor_id,
        ).exists():
            raise ValidationError(
                {"instructor": "The instructor must be assigned to this course."}
            )

    def __str__(self):
        return f"{self.course} — {self.date} {self.start_time}"


class AttendanceRecord(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        EXCUSED = "excused", "Excused"

    schedule = models.ForeignKey(
        TrainingSchedule,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )
    enrolment = models.ForeignKey(
        Enrolment,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )
    status = models.CharField(max_length=8, choices=Status.choices)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_training_attendance",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["schedule__date", "enrolment__student__last_name"]
        constraints = [
            models.UniqueConstraint(
                fields=("schedule", "enrolment"),
                name="training_attendance_schedule_enrolment_unique",
            )
        ]

    def clean(self):
        if self.schedule_id and self.enrolment_id:
            if self.schedule.course_id != self.enrolment.course_id:
                raise ValidationError("Attendance schedule and enrolment must be for the same course.")
            if self.enrolment.status not in {
                Enrolment.Status.APPROVED,
                Enrolment.Status.ACTIVE,
                Enrolment.Status.COMPLETED,
            }:
                raise ValidationError("Attendance requires an approved course enrolment.")

    def __str__(self):
        return f"{self.enrolment.student} — {self.schedule}"


class LessonProgress(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"

    enrolment = models.ForeignKey(
        Enrolment,
        on_delete=models.CASCADE,
        related_name="lesson_progress",
    )
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="progress_records")
    status = models.CharField(max_length=16, choices=Status.choices)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_lesson_progress",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["lesson__module__position", "lesson__position"]
        constraints = [
            models.UniqueConstraint(
                fields=("enrolment", "lesson"),
                name="training_lesson_progress_unique",
            )
        ]

    def clean(self):
        if self.enrolment_id and self.lesson_id:
            if self.enrolment.course_id != self.lesson.module.course_id:
                raise ValidationError("Lesson progress must belong to the enrolment course.")

    def __str__(self):
        return f"{self.enrolment.student} — {self.lesson}"
