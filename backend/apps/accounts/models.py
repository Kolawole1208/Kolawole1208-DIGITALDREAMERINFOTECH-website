import uuid

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


def build_reference(prefix):
    return f"{prefix}-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:16].upper()}"


def build_quotation_reference():
    return build_reference("DDI-Q")


def build_siwes_reference():
    return build_reference("DDI-S")


class PlatformUserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", "administrator")
        return super().create_superuser(
            username,
            email=email,
            password=password,
            **extra_fields,
        )


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMINISTRATOR = "administrator", "Administrator"
        CUSTOMER = "customer", "Customer"
        STUDENT = "student", "Student"
        INSTRUCTOR = "instructor", "Instructor"
        STAFF = "staff", "Staff"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True,
    )
    email = models.EmailField()
    objects = PlatformUserManager()
    REQUIRED_FIELDS = ["email", "first_name", "last_name"]

    class Meta:
        ordering = ["username"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="accounts_user_email_ci_unique",
            ),
        ]
        permissions = [
            ("manage_platform", "Can manage platform settings and access"),
            ("manage_training", "Can manage training programmes"),
            ("manage_commerce", "Can manage products and orders"),
        ]

    def __str__(self):
        return self.get_full_name() or self.username


class CustomerProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )
    phone = models.CharField(max_length=30, blank=True)
    organization = models.CharField(max_length=180, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Customer profile: {self.user}"


class StudentProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    phone = models.CharField(max_length=30, blank=True)
    institution = models.CharField(max_length=180, blank=True)
    department = models.CharField(max_length=180, blank=True)
    course_of_study = models.CharField(max_length=180, blank=True)
    training_interests = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Student profile: {self.user}"


class QuotationRequest(models.Model):
    class Category(models.TextChoices):
        IT_SOLUTIONS = "it_solutions", "IT Solutions"
        WEB_DEVELOPMENT = "web_development", "Web Development"
        CLOUD_DEVOPS = "cloud_devops", "Cloud and DevOps"
        AI_AUTOMATION = "ai_automation", "AI and Automation"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        NEW = "new", "New"
        REVIEWING = "reviewing", "Reviewing"
        QUOTED = "quoted", "Quoted"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        CLOSED = "closed", "Closed"

    reference = models.CharField(
        max_length=32,
        unique=True,
        default=build_quotation_reference,
        editable=False,
    )
    customer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="quotation_requests",
    )
    full_name = models.CharField(max_length=160)
    email = models.EmailField()
    phone = models.CharField(max_length=30)
    category = models.CharField(max_length=24, choices=Category.choices)
    service = models.CharField(max_length=180, blank=True)
    requirements = models.TextField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("manage_quotation_requests", "Can review and manage quotation requests"),
        ]

    def __str__(self):
        return f"{self.reference}: {self.get_category_display()}"


class SIWESApplication(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"
        AWAITING_INFORMATION = "awaiting_information", "Awaiting information"
        PLACEMENT_ASSIGNED = "placement_assigned", "Placement assigned"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"

    reference = models.CharField(
        max_length=32,
        unique=True,
        default=build_siwes_reference,
        editable=False,
    )
    student = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="siwes_applications",
    )
    institution = models.CharField(max_length=180)
    department = models.CharField(max_length=180)
    course_of_study = models.CharField(max_length=180)
    duration_months = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(24)]
    )
    start_date = models.DateField()
    end_date = models.DateField()
    training_interests = models.TextField()
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.SUBMITTED,
        db_index=True,
    )
    information_requested = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_siwes_applications",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at"]
        permissions = [
            ("review_siwes_applications", "Can review SIWES applications"),
        ]

    def __str__(self):
        return f"{self.reference}: {self.student}"


class SIWESPlacement(models.Model):
    application = models.OneToOneField(
        SIWESApplication,
        on_delete=models.CASCADE,
        related_name="placement",
    )
    organization = models.CharField(max_length=180)
    role_title = models.CharField(max_length=180, blank=True)
    location = models.CharField(max_length=240, blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    supervisor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supervised_siwes_placements",
        limit_choices_to={"role__in": (User.Role.INSTRUCTOR, User.Role.STAFF)},
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="created_siwes_placements",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        errors = {}
        if self.application_id and self.application.status not in {
            SIWESApplication.Status.APPROVED,
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
        }:
            errors["application"] = "Approve the application before assigning a placement."
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = "Placement end date must be on or after its start date."
        if self.supervisor_id and self.supervisor.role not in {
            User.Role.INSTRUCTOR,
            User.Role.STAFF,
        }:
            errors["supervisor"] = "A SIWES supervisor must be an instructor or staff member."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.application.reference}: {self.organization}"


class SIWESProgressUpdate(models.Model):
    placement = models.ForeignKey(
        SIWESPlacement,
        on_delete=models.CASCADE,
        related_name="progress_updates",
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="siwes_progress_updates",
    )
    update_text = models.TextField()
    visible_to_student = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Progress update for {self.placement.application.reference}"
