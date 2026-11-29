from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import (
    CustomerProfile,
    QuotationRequest,
    SIWESApplication,
    SIWESPlacement,
    SIWESProgressUpdate,
    StudentProfile,
)
from .services import transition_siwes_application

User = get_user_model()


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email", "first_name", "last_name", "role")
        read_only_fields = ("id", "username", "role")


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(
        choices=(User.Role.CUSTOMER, User.Role.STUDENT),
        default=User.Role.CUSTOMER,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "password",
            "first_name",
            "last_name",
            "role",
        )
        read_only_fields = ("id",)
        extra_kwargs = {
            "username": {"min_length": 3, "max_length": 150},
            "email": {"required": True},
            "first_name": {"required": True},
            "last_name": {"required": True},
        }

    def validate_username(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(username__iexact=normalized).exists():
            raise serializers.ValidationError("An account with this username already exists.")
        return normalized

    def validate_email(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return normalized

    def validate(self, attrs):
        candidate = User(
            username=attrs["username"],
            email=attrs["email"],
            first_name=attrs["first_name"],
            last_name=attrs["last_name"],
        )
        try:
            password_validation.validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": error.messages}) from error
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")
        role = validated_data["role"]
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        if role == User.Role.STUDENT:
            StudentProfile.objects.create(user=user)
        else:
            CustomerProfile.objects.create(user=user)
        return user


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("email", "first_name", "last_name")

    def validate_email(self, value):
        normalized = value.strip().lower()
        existing = User.objects.filter(email__iexact=normalized).exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError("This email is already in use.")
        return normalized


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError(
                {"current_password": "The current password is incorrect."}
            )
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError(
                {"new_password": "Choose a password different from your current password."}
            )
        if attrs["new_password"] != attrs["confirm_new_password"]:
            raise serializers.ValidationError(
                {"confirm_new_password": "The new passwords do not match."}
            )
        try:
            password_validation.validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                {"new_password": error.messages}
            ) from error
        return attrs


class CustomerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerProfile
        fields = ("phone", "organization")


class StudentProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentProfile
        fields = (
            "phone",
            "institution",
            "department",
            "course_of_study",
            "training_interests",
        )


class StaffStudentSerializer(serializers.ModelSerializer):
    profile = StudentProfileSerializer(source="student_profile", read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "date_joined",
            "profile",
        )
        read_only_fields = fields


class QuotationRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuotationRequest
        fields = (
            "reference",
            "full_name",
            "email",
            "phone",
            "category",
            "service",
            "requirements",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("reference", "status", "created_at", "updated_at")
        extra_kwargs = {
            "full_name": {"max_length": 160},
            "phone": {"max_length": 30},
            "service": {"required": False, "allow_blank": True, "max_length": 180},
            "requirements": {"max_length": 5000},
        }

    def validate_full_name(self, value):
        return value.strip()

    def validate_requirements(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Please describe your requirements.")
        return value

    def create(self, validated_data):
        request = self.context["request"]
        customer = request.user if request.user.is_authenticated else None
        return QuotationRequest.objects.create(customer=customer, **validated_data)


class QuotationStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuotationRequest
        fields = ("status",)


class SIWESApplicationSerializer(serializers.ModelSerializer):
    placement = serializers.SerializerMethodField()
    information_requested = serializers.SerializerMethodField()

    class Meta:
        model = SIWESApplication
        fields = (
            "reference",
            "institution",
            "department",
            "course_of_study",
            "duration_months",
            "start_date",
            "end_date",
            "training_interests",
            "status",
            "information_requested",
            "placement",
            "submitted_at",
            "updated_at",
        )
        read_only_fields = (
            "reference",
            "status",
            "information_requested",
            "placement",
            "submitted_at",
            "updated_at",
        )
        extra_kwargs = {
            "institution": {"max_length": 180},
            "department": {"max_length": 180},
            "course_of_study": {"max_length": 180},
            "training_interests": {"max_length": 5000},
        }

    def validate(self, attrs):
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start_date and end_date and end_date <= start_date:
            raise serializers.ValidationError(
                {"end_date": "End date must be after the start date."}
            )
        return attrs

    def create(self, validated_data):
        return SIWESApplication.objects.create(
            student=self.context["request"].user,
            **validated_data,
        )

    def get_information_requested(self, obj):
        if obj.status == SIWESApplication.Status.AWAITING_INFORMATION:
            return obj.information_requested
        return ""

    def get_placement(self, obj):
        if obj.status not in {
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
            SIWESApplication.Status.IN_PROGRESS,
            SIWESApplication.Status.COMPLETED,
        }:
            return None
        placement = getattr(obj, "placement", None)
        if placement is None:
            return None
        request = self.context.get("request")
        visible_updates = placement.progress_updates.all()
        if request and request.user.role == User.Role.STUDENT:
            visible_updates = visible_updates.filter(visible_to_student=True)
        return {
            "id": placement.pk,
            "organization": placement.organization,
            "role_title": placement.role_title,
            "location": placement.location,
            "start_date": placement.start_date,
            "end_date": placement.end_date,
            "supervisor": (
                {
                    "name": placement.supervisor.get_full_name()
                    or placement.supervisor.username,
                    "email": placement.supervisor.email,
                }
                if placement.supervisor_id
                else None
            ),
            "progress_updates": SIWESProgressUpdateSerializer(
                visible_updates,
                many=True,
            ).data,
        }


class SIWESApplicationStatusSerializer(serializers.ModelSerializer):
    information_requested = serializers.CharField(required=False, allow_blank=True, max_length=5000)

    class Meta:
        model = SIWESApplication
        fields = ("status", "information_requested")

    def validate(self, attrs):
        new_status = attrs["status"]
        information = attrs.get("information_requested", "")
        if (
            new_status == SIWESApplication.Status.AWAITING_INFORMATION
            and not information.strip()
        ):
            raise serializers.ValidationError(
                {"information_requested": "Add the information the student needs to provide."}
            )
        return attrs


class StaffSIWESApplicationSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_email = serializers.EmailField(source="student.email", read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SIWESApplication
        fields = (
            "reference",
            "student_name",
            "student_email",
            "institution",
            "department",
            "course_of_study",
            "duration_months",
            "start_date",
            "end_date",
            "training_interests",
            "status",
            "information_requested",
            "reviewed_by_name",
            "reviewed_at",
            "submitted_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.username

    def get_reviewed_by_name(self, obj):
        if not obj.reviewed_by_id:
            return None
        return obj.reviewed_by.get_full_name() or obj.reviewed_by.username


class SIWESApplicationUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SIWESApplication
        fields = (
            "institution",
            "department",
            "course_of_study",
            "duration_months",
            "start_date",
            "end_date",
            "training_interests",
        )
        extra_kwargs = {
            "institution": {"max_length": 180},
            "department": {"max_length": 180},
            "course_of_study": {"max_length": 180},
            "training_interests": {"max_length": 5000},
        }

    def validate(self, attrs):
        if self.instance.status not in {
            SIWESApplication.Status.SUBMITTED,
            SIWESApplication.Status.AWAITING_INFORMATION,
        }:
            raise serializers.ValidationError(
                "This application can no longer be edited by the student."
            )
        start = attrs.get("start_date", self.instance.start_date)
        end = attrs.get("end_date", self.instance.end_date)
        if end <= start:
            raise serializers.ValidationError(
                {"end_date": "End date must be after the start date."}
            )
        return attrs

    def update(self, instance, validated_data):
        if instance.status == SIWESApplication.Status.AWAITING_INFORMATION:
            instance.status = SIWESApplication.Status.SUBMITTED
            instance.information_requested = ""
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


class SIWESProgressUpdateSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SIWESProgressUpdate
        fields = (
            "id",
            "update_text",
            "visible_to_student",
            "created_by_name",
            "created_at",
        )
        read_only_fields = (
            "id",
            "visible_to_student",
            "created_by_name",
            "created_at",
        )
        extra_kwargs = {
            "update_text": {"max_length": 5000},
            "visible_to_student": {"required": False},
        }

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.username


class StaffSIWESPlacementSerializer(serializers.ModelSerializer):
    application_reference = serializers.CharField(
        source="application.reference",
        read_only=True,
    )
    student_name = serializers.SerializerMethodField()
    student_institution = serializers.CharField(
        source="application.institution",
        read_only=True,
    )
    application_status = serializers.CharField(
        source="application.status",
        read_only=True,
    )
    supervisor_name = serializers.SerializerMethodField()
    progress_updates = SIWESProgressUpdateSerializer(many=True, read_only=True)

    class Meta:
        model = SIWESPlacement
        fields = (
            "id",
            "application_reference",
            "student_name",
            "student_institution",
            "application_status",
            "organization",
            "role_title",
            "location",
            "start_date",
            "end_date",
            "supervisor",
            "supervisor_name",
            "progress_updates",
        )
        read_only_fields = fields

    def get_student_name(self, obj):
        student = obj.application.student
        return student.get_full_name() or student.username

    def get_supervisor_name(self, obj):
        if not obj.supervisor_id:
            return None
        return obj.supervisor.get_full_name() or obj.supervisor.username


class StaffSIWESPlacementUpdateSerializer(serializers.ModelSerializer):
    supervisor = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(
            role__in=(User.Role.INSTRUCTOR, User.Role.STAFF),
            is_active=True,
        ),
        allow_null=True,
        required=False,
    )

    class Meta:
        model = SIWESPlacement
        fields = (
            "organization",
            "role_title",
            "location",
            "start_date",
            "end_date",
            "supervisor",
        )

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": "Placement end date must be on or after its start date."}
            )
        return attrs


class SIWESPlacementReadSerializer(serializers.ModelSerializer):
    supervisor_name = serializers.SerializerMethodField()
    supervisor_email = serializers.SerializerMethodField()
    progress_updates = serializers.SerializerMethodField()

    class Meta:
        model = SIWESPlacement
        fields = (
            "id",
            "organization",
            "role_title",
            "location",
            "start_date",
            "end_date",
            "supervisor_name",
            "supervisor_email",
            "progress_updates",
        )

    def get_supervisor_name(self, obj):
        if not obj.supervisor:
            return ""
        return obj.supervisor.get_full_name() or obj.supervisor.username

    def get_supervisor_email(self, obj):
        return obj.supervisor.email if obj.supervisor else ""

    def get_progress_updates(self, obj):
        updates = obj.progress_updates.all()
        request = self.context.get("request")
        if not request or request.user.role == User.Role.STUDENT:
            updates = updates.filter(visible_to_student=True)
        return SIWESProgressUpdateSerializer(updates, many=True).data


class SIWESPlacementAdminSerializer(serializers.ModelSerializer):
    application = serializers.SlugRelatedField(
        slug_field="reference",
        queryset=SIWESApplication.objects.all(),
    )

    class Meta:
        model = SIWESPlacement
        fields = (
            "id",
            "application",
            "organization",
            "role_title",
            "location",
            "start_date",
            "end_date",
            "supervisor",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def validate_supervisor(self, user):
        if user and (
            user.role not in (User.Role.INSTRUCTOR, User.Role.STAFF)
            or not user.is_active
        ):
            raise serializers.ValidationError(
                "A SIWES supervisor must be an active Instructor or Staff account."
            )
        return user

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": "Placement end date must be on or after its start date."}
            )
        application = attrs.get("application", getattr(self.instance, "application", None))
        if (
            application
            and application.status
            not in {
                SIWESApplication.Status.APPROVED,
                SIWESApplication.Status.PLACEMENT_ASSIGNED,
            }
        ):
            raise serializers.ValidationError(
                {"application": "Approve the SIWES application before assigning a placement."}
            )
        if (
            application
            and self.instance is None
            and SIWESPlacement.objects.filter(application=application).exists()
        ):
            raise serializers.ValidationError(
                {"application": "A placement is already assigned to this application."}
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        request = self.context["request"]
        application = SIWESApplication.objects.select_for_update().get(
            pk=validated_data["application"].pk
        )
        if application.status not in {
            SIWESApplication.Status.APPROVED,
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
        }:
            raise serializers.ValidationError(
                {"application": "Approve the SIWES application before assigning a placement."}
            )
        if SIWESPlacement.objects.filter(application=application).exists():
            raise serializers.ValidationError(
                {"application": "A placement is already assigned to this application."}
            )
        validated_data["application"] = application
        placement = SIWESPlacement.objects.create(
            created_by=request.user,
            **validated_data,
        )
        transition_siwes_application(
            placement.application_id,
            request.user,
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
        )
        return placement
